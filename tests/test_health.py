"""/api/health checks the database, and the admin client-ip view."""
import pytest
from sqlalchemy.exc import OperationalError

from app.db import get_db
from app.main import app
from app.routers import health as health_module


@pytest.fixture(autouse=True)
def fresh_health_cache():
    health_module.reset_db_check_cache()
    yield
    health_module.reset_db_check_cache()


class _BrokenSession:
    def execute(self, *args, **kwargs):
        raise OperationalError("SELECT 1", {}, Exception("password authentication failed"))

    def close(self):
        pass


def _break_database():
    def broken():
        yield _BrokenSession()

    app.dependency_overrides[get_db] = broken


def test_health_reports_database_ok(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["database"] == "ok"
    assert body["database_check_cached"] is False
    assert body["cities_total"] >= 1


def test_health_is_503_when_database_is_unreachable(client):
    # The app is up but every query fails: the outage a shallow check missed.
    _break_database()
    res = client.get("/api/health")
    assert res.status_code == 503
    assert res.json()["database"] == "unreachable"
    assert "password" not in res.text  # error details stay in the logs


def test_successful_check_is_cached_but_failure_is_not(client):
    assert client.get("/api/health").json()["database_check_cached"] is False
    assert client.get("/api/health").json()["database_check_cached"] is True

    health_module.reset_db_check_cache()
    _break_database()
    assert client.get("/api/health").status_code == 503
    assert client.get("/api/health").status_code == 503  # still checks for real


def test_health_reports_the_deployed_commit(client, monkeypatch):
    monkeypatch.setenv("RENDER_GIT_COMMIT", "abc1234def")
    assert client.get("/api/health").json()["commit"] == "abc1234def"


def test_client_ip_view_is_off_without_admin_token(client, monkeypatch):
    monkeypatch.setattr(health_module, "ADMIN_TOKEN", None)
    assert client.get("/api/health/client-ip").status_code == 404


def test_client_ip_view_needs_the_admin_token(client, monkeypatch):
    monkeypatch.setattr(health_module, "ADMIN_TOKEN", "s3cret-token")
    assert client.get("/api/health/client-ip").status_code == 401
    assert client.get("/api/health/client-ip", headers={"X-Admin-Token": "wrong"}).status_code == 401


def test_client_ip_view_shows_what_the_limiter_sees(client, monkeypatch):
    from app import limiter as limiter_module

    monkeypatch.setattr(health_module, "ADMIN_TOKEN", "s3cret-token")
    monkeypatch.setattr(limiter_module, "CLIENT_IP_HEADER", "CF-Connecting-IP")
    res = client.get(
        "/api/health/client-ip",
        headers={"X-Admin-Token": "s3cret-token", "CF-Connecting-IP": "203.0.113.5"},
    )
    assert res.status_code == 200
    assert res.json()["rate_limit_ip"] == "203.0.113.5"
    assert res.json()["cf_connecting_ip"] == "203.0.113.5"
