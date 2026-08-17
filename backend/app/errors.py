"""One JSON error shape for the whole API.

    {"detail": ..., "code": "not_found", "request_id": "…"}

`detail` keeps FastAPI's meaning (a message string, or the list of field
problems for a 422) so existing clients keep working. `code` is a stable
machine-readable name for the status, so clients can branch without
parsing English, and `request_id` ties the error to the server log line.

Unhandled exceptions (500) are turned into this shape by the request-id
middleware, which still knows the id at that point.
"""

from typing import Any

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .request_id import current_request_id

CODES = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    422: "validation_error",
    429: "too_many_requests",
    500: "internal_error",
}


def error_body(status: int, detail: Any) -> dict:
    """The JSON body every error shares: detail, a stable machine-readable code, and the request id
    to quote when reporting a problem.
    """
    return {
        "detail": detail,
        "code": CODES.get(status, "error"),
        "request_id": current_request_id(),
    }


def field_errors(exc: RequestValidationError) -> list[dict]:
    """The 422 field list without FastAPI's echo of the submitted value.
    The echo can leak secrets (a password that failed a length check ends
    up in the response and any log of it) and can be unserialisable (a NaN
    reading made the error handler itself crash with a 500)."""
    return [{k: v for k, v in err.items() if k not in ("input", "ctx", "url")}
            for err in jsonable_encoder(exc.errors(), custom_encoder={float: repr})]


def install(app: FastAPI) -> None:
    """Register handlers so HTTP and validation errors both use error_body."""
    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        """HTTPException as the shared error body, keeping any headers such as WWW-Authenticate."""
        return JSONResponse(error_body(exc.status_code, exc.detail),
                            status_code=exc.status_code,
                            headers=getattr(exc, "headers", None))

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        """422 with the field list, minus the echoed input (see field_errors)."""
        return JSONResponse(error_body(422, field_errors(exc)), status_code=422)

