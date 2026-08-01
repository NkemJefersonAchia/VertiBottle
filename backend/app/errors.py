"""One JSON error shape for the whole API.

    {"detail": ..., "code": "not_found", "request_id": "…"}

`detail` keeps FastAPI's meaning (a message string, or the list of field
problems for a 422) so existing clients keep working. `code` is a stable
machine-readable name for the status, so clients can branch without
parsing English, and `request_id` ties the error to the server log line.
"""

import logging

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .request_id import current_request_id

log = logging.getLogger("vertibottle.errors")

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


def error_body(status: int, detail) -> dict:
    return {
        "detail": detail,
        "code": CODES.get(status, "error"),
        "request_id": current_request_id(),
    }


def install(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        return JSONResponse(error_body(exc.status_code, exc.detail),
                            status_code=exc.status_code,
                            headers=getattr(exc, "headers", None))

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        return JSONResponse(error_body(422, jsonable_encoder(exc.errors())),
                            status_code=422)

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception):
        # Never leak a stack trace or SQL to the client; the full traceback
        # goes to the log under the same request id the client receives.
        log.exception("unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(error_body(500, "Internal server error"), status_code=500)
