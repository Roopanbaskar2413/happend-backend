"""Request IDs: one id per request, on every log line and every response.

When a user reports "it broke", the X-Request-ID header on the failed
response (or the `request_id` in a 500 body) finds every log line from that
request in Render's logs. An incoming X-Request-ID is reused when it looks
sane, so an id set by a proxy or the frontend follows the request through.
"""
from __future__ import annotations

import json
import logging
import re
import time
import uuid
from contextvars import ContextVar

REQUEST_ID_HEADER = "X-Request-ID"
_VALID_INCOMING_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")
_QUIET_PATHS = {"/api/health"}  # pinged every few minutes; logging each one is noise

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)
access_logger = logging.getLogger("http")


def current_request_id() -> str | None:
    return request_id_var.get()


def install_log_record_factory() -> None:
    """Every LogRecord gets a `request_id` attribute ("-" outside a request),
    so a format string can always use %(request_id)s -- including records
    from libraries that know nothing about request ids."""
    previous = logging.getLogRecordFactory()
    if getattr(previous, "_adds_request_id", False):
        return

    def factory(*args, **kwargs):
        record = previous(*args, **kwargs)
        record.request_id = request_id_var.get() or "-"
        return record

    factory._adds_request_id = True  # type: ignore[attr-defined]
    logging.setLogRecordFactory(factory)


def _pick_request_id(scope) -> str:
    for name, value in scope.get("headers", []):
        if name == b"x-request-id":
            candidate = value.decode("latin-1")
            if _VALID_INCOMING_ID.match(candidate):
                return candidate
            break
    return uuid.uuid4().hex


class RequestIdMiddleware:
    """Plain ASGI middleware (not BaseHTTPMiddleware) so the context variable
    is set for the whole request, including sync endpoints that FastAPI runs
    in a worker thread (Starlette copies the context into that thread).

    Also the last line of defence for unhandled exceptions: logs the traceback
    with the request id and returns a JSON 500 that carries the id, instead of
    a bare "Internal Server Error" nobody can trace."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = _pick_request_id(scope)
        token = request_id_var.set(request_id)
        start = time.perf_counter()
        status_code = 500
        response_started = False

        async def send_with_id(message):
            nonlocal status_code, response_started
            if message["type"] == "http.response.start":
                response_started = True
                status_code = message["status"]
                headers = list(message.get("headers", []))
                headers.append((REQUEST_ID_HEADER.lower().encode(), request_id.encode()))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        except Exception:  # noqa: BLE001
            access_logger.exception("unhandled error on %s %s", scope.get("method"), scope.get("path"))
            if response_started:
                raise
            body = json.dumps({"detail": "internal server error", "request_id": request_id}).encode()
            await send_with_id(
                {
                    "type": "http.response.start",
                    "status": 500,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode()),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": body})
        finally:
            elapsed_ms = (time.perf_counter() - start) * 1000
            level = logging.DEBUG if scope.get("path") in _QUIET_PATHS and status_code < 500 else logging.INFO
            access_logger.log(
                level,
                "%s %s -> %d in %.0fms",
                scope.get("method"),
                scope.get("path"),
                status_code,
                elapsed_ms,
            )
            request_id_var.reset(token)
