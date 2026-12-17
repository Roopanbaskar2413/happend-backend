"""Every response carries an X-Request-ID, every log line during a request
carries the same id, and an unhandled error returns it in a JSON 500."""
import logging

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.request_context import RequestIdMiddleware, current_request_id, install_log_record_factory


def _app():
    app = FastAPI()
    app.add_middleware(RequestIdMiddleware)

    @app.get("/ok")
    def ok():
        logging.getLogger("test.handler").warning("inside handler")
        return {"request_id": current_request_id()}

    @app.get("/boom")
    def boom():
        raise RuntimeError("something broke")

    return app


def test_response_has_a_request_id_matching_the_handler_context():
    res = TestClient(_app()).get("/ok")
    rid = res.headers["X-Request-ID"]
    assert len(rid) == 32
    assert res.json()["request_id"] == rid


def test_each_request_gets_its_own_id():
    client = TestClient(_app())
    assert client.get("/ok").headers["X-Request-ID"] != client.get("/ok").headers["X-Request-ID"]


def test_sane_incoming_id_is_reused_and_junk_is_replaced():
    client = TestClient(_app())
    assert client.get("/ok", headers={"X-Request-ID": "frontend-abc12345"}).headers["X-Request-ID"] == "frontend-abc12345"
    junk = client.get("/ok", headers={"X-Request-ID": "bad id\nwith newline"}).headers["X-Request-ID"]
    assert junk != "bad id\nwith newline" and len(junk) == 32


def test_log_lines_carry_the_request_id(caplog):
    install_log_record_factory()
    with caplog.at_level(logging.INFO):
        rid = TestClient(_app()).get("/ok").headers["X-Request-ID"]
    handler_records = [r for r in caplog.records if r.getMessage() == "inside handler"]
    assert handler_records and handler_records[0].request_id == rid
    access = [r for r in caplog.records if r.name == "http"]
    assert access and access[0].request_id == rid and "GET /ok -> 200" in access[0].getMessage()


def test_unhandled_error_returns_json_500_with_the_id(caplog):
    install_log_record_factory()
    with caplog.at_level(logging.ERROR, logger="http"):
        res = TestClient(_app(), raise_server_exceptions=False).get("/boom")
    assert res.status_code == 500
    assert res.json() == {"detail": "internal server error", "request_id": res.headers["X-Request-ID"]}
    assert "something broke" not in res.text
    errors = [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert errors and errors[0].request_id == res.headers["X-Request-ID"]


def test_main_app_exposes_the_header_to_the_browser(client):
    res = client.get("/api/cities", headers={"Origin": "http://localhost:5173"})
    assert res.headers.get("X-Request-ID")
    assert "x-request-id" in res.headers.get("access-control-expose-headers", "").lower()
