"""Rate limits must see each visitor's real IP behind Render's proxy, and a
client must not be able to pick its own bucket by forging a header."""
import pytest
from starlette.requests import Request

from app import limiter as limiter_module
from app.limiter import client_ip


def _request(headers=None, peer="10.0.0.1"):
    raw = [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()]
    return Request({"type": "http", "headers": raw, "client": (peer, 1234)})


def test_without_proxy_settings_the_peer_address_is_used():
    req = _request({"X-Forwarded-For": "1.2.3.4", "CF-Connecting-IP": "5.6.7.8"})
    assert client_ip(req, header="", hops=0) == "10.0.0.1"


def test_trusted_header_wins_when_configured():
    req = _request({"CF-Connecting-IP": "203.0.113.9", "X-Forwarded-For": "1.1.1.1, 2.2.2.2"})
    assert client_ip(req, header="CF-Connecting-IP", hops=1) == "203.0.113.9"


def test_invalid_trusted_header_falls_back_to_forwarded_for():
    req = _request({"CF-Connecting-IP": "not-an-ip", "X-Forwarded-For": "198.51.100.7"})
    assert client_ip(req, header="CF-Connecting-IP", hops=1) == "198.51.100.7"


def test_forged_leftmost_forwarded_for_entry_is_ignored():
    # The client sent "X-Forwarded-For: 6.6.6.6"; the one trusted proxy
    # appended the address it actually saw.
    req = _request({"X-Forwarded-For": "6.6.6.6, 198.51.100.7"})
    assert client_ip(req, header="", hops=1) == "198.51.100.7"


def test_two_proxy_hops_take_the_second_from_the_right():
    req = _request({"X-Forwarded-For": "6.6.6.6, 198.51.100.7, 172.70.1.1"})
    assert client_ip(req, header="", hops=2) == "198.51.100.7"


def test_too_short_forwarded_for_falls_back_to_peer():
    req = _request({"X-Forwarded-For": "198.51.100.7"})
    assert client_ip(req, header="", hops=2) == "10.0.0.1"


def test_ipv6_is_normalised():
    req = _request({"CF-Connecting-IP": "2001:DB8::0001"})
    assert client_ip(req, header="CF-Connecting-IP", hops=0) == "2001:db8::1"


@pytest.fixture()
def behind_cloudflare(monkeypatch):
    monkeypatch.setattr(limiter_module, "CLIENT_IP_HEADER", "CF-Connecting-IP")
    monkeypatch.setattr(limiter_module, "TRUSTED_PROXY_HOPS", 1)


def _bad_login(client, ip, spoof=None):
    headers = {"CF-Connecting-IP": ip}
    if spoof:
        headers["X-Forwarded-For"] = spoof
    return client.post(
        "/api/auth/login", json={"email": "nobody@example.com", "password": "wrongpassword1"}, headers=headers
    )


def test_one_visitor_hitting_the_login_limit_does_not_lock_out_others(client, behind_cloudflare):
    # Before: every request on Render looked like it came from the proxy, so
    # ten failed logins from anyone blocked logins for everyone.
    for _ in range(10):
        assert _bad_login(client, "203.0.113.1").status_code == 401
    assert _bad_login(client, "203.0.113.1").status_code == 429
    assert _bad_login(client, "203.0.113.2").status_code == 401


def test_forging_forwarded_for_does_not_reset_the_limit(client, behind_cloudflare):
    for i in range(10):
        assert _bad_login(client, "203.0.113.1", spoof=f"9.9.9.{i}").status_code == 401
    assert _bad_login(client, "203.0.113.1", spoof="9.9.9.99").status_code == 429
