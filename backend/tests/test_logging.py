"""Structured logging: JSON lines carry level, logger, extras and request id."""

import json
import logging

from app.logging_setup import JsonFormatter, RequestIdFilter
from app.request_id import request_id_var


def _record(msg="hello", **extra):
    """A log record with the request id filled in."""
    rec = logging.makeLogRecord({"name": "vertibottle.test", "levelname": "INFO",
                                 "levelno": logging.INFO, "msg": msg, **extra})
    RequestIdFilter().filter(rec)
    return rec


def test_json_line_has_core_fields():
    """A JSON log line has the message, level, logger and a "-" request id outside a request."""
    line = json.loads(JsonFormatter().format(_record()))
    assert line["msg"] == "hello"
    assert line["level"] == "info"
    assert line["logger"] == "vertibottle.test"
    assert line["request_id"] == "-"


def test_json_line_includes_request_id_and_extras():
    """Inside a request the line carries its id, and extra= fields become their own keys."""
    token = request_id_var.set("req-42")
    try:
        line = json.loads(JsonFormatter().format(_record(status=200, path="/x")))
    finally:
        request_id_var.reset(token)
    assert line["request_id"] == "req-42"
    assert line["status"] == 200 and line["path"] == "/x"
