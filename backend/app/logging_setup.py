"""Application logging.

LOG_FORMAT=text (default) gives readable lines for a terminal;
LOG_FORMAT=json gives one JSON object per line for a log collector (Render,
Loki, CloudWatch...). Both include the request id when the line was written
while handling a request.
"""

import json
import logging
import sys
from datetime import UTC, datetime

from .request_id import current_request_id


class RequestIdFilter(logging.Filter):
    """Adds the current request id to each log record."""
    def filter(self, record: logging.LogRecord) -> bool:
        """Stamp the current request id on every record, or "-" outside a request."""
        record.request_id = current_request_id() or "-"
        return True


class JsonFormatter(logging.Formatter):
    # Attributes every LogRecord has; anything else was passed via `extra=`
    # and is worth emitting as its own field.
    """Formats each log record as one JSON line."""
    _STANDARD = set(vars(logging.makeLogRecord({}))) | {"message", "asctime", "request_id"}

    def format(self, record: logging.LogRecord) -> str:
        """One JSON object per line, with any extra= fields kept as their own keys and tracebacks
        under exc.
        """
        out = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname.lower(),
            "logger": record.name,
            "msg": record.getMessage(),
            "request_id": getattr(record, "request_id", None),
        }
        for key, value in vars(record).items():
            if key not in self._STANDARD:
                out[key] = value
        if record.exc_info:
            out["exc"] = self.formatException(record.exc_info)
        return json.dumps(out, default=str)


TEXT_FORMAT = "%(asctime)s %(levelname)-7s %(name)s [%(request_id)s] %(message)s"


def configure(fmt: str = "text", level: str = "INFO") -> None:
    """Send the vertibottle loggers to stdout as text or JSON, tagged with the request id. Safe to
    call more than once.
    """
    handler = logging.StreamHandler(sys.stdout)
    handler.addFilter(RequestIdFilter())
    handler.setFormatter(JsonFormatter() if fmt == "json" else logging.Formatter(TEXT_FORMAT))
    root = logging.getLogger("vertibottle")
    root.handlers[:] = [handler]
    root.setLevel(level.upper())
    root.propagate = False
