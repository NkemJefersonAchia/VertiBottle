"""Request IDs.

Every request gets an id: the caller's X-Request-ID if it sent a sane one
(so a proxy or the frontend can correlate), otherwise a fresh one. It is
echoed in the response header, stored in a context variable for log lines,
and included in error bodies so a user can quote it in a bug report.
"""

import json
import logging
import re
import time
import uuid
from contextvars import ContextVar

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from . import metrics

HEADER = "X-Request-ID"
_VALID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")

access_log = logging.getLogger("vertibottle.access")
error_log = logging.getLogger("vertibottle.errors")

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)


def current_request_id() -> str | None:
    """The id of the request being handled, or None outside one."""
    return request_id_var.get()


class RequestIdMiddleware:
    """Pure ASGI middleware (not BaseHTTPMiddleware) so it adds no task hop
    and works with streaming responses such as the CSV export."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming = dict(scope.get("headers") or []).get(HEADER.lower().encode(), b"").decode()
        rid = incoming if _VALID.match(incoming) else uuid.uuid4().hex
        token = request_id_var.set(rid)

        started = time.perf_counter()
        status = 500  # if the app dies before responding
        response_started = False

        async def send_with_id(message: Message) -> None:
            """Add the X-Request-ID header to the response and note its status for the access log
            and metrics.
            """
            nonlocal status, response_started
            if message["type"] == "http.response.start":
                response_started = True
                status = message["status"]
                headers = list(message.get("headers", []))
                headers.append((HEADER.lower().encode(), rid.encode()))
                message["headers"] = headers
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        except Exception:
            # Handled here rather than by an app-level exception handler,
            # because Starlette runs those outside user middleware, after
            # the request id is gone. Never leak a traceback or SQL to the
            # client; the full trace is logged under the id the client gets.
            error_log.exception("unhandled error on %s %s",
                                scope.get("method"), scope.get("path"))
            if response_started:
                raise
            from .errors import error_body  # local: errors imports this module
            body = json.dumps(error_body(500, "Internal server error")).encode()
            await send_with_id({"type": "http.response.start", "status": 500,
                                "headers": [(b"content-type", b"application/json")]})
            await send_with_id({"type": "http.response.body", "body": body})
        finally:
            path = scope.get("path", "")
            # Static assets would drown the API lines; only log the API.
            if path.startswith("/api/"):
                metrics.count_request(scope.get("method", ""), status)
                access_log.info(
                    "%s %s %d", scope.get("method"), path, status,
                    extra={"method": scope.get("method"), "path": path, "status": status,
                           "duration_ms": round((time.perf_counter() - started) * 1000, 1)})
            request_id_var.reset(token)
