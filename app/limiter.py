"""Shared rate limiter instance. Kept in its own module (not main.py) so
routers can import it without a circular import.

Rate limits are keyed by the caller's IP, so getting the *real* client IP
matters. On Render every request reaches the app through Render's proxy, so
`request.client.host` is the proxy's address, not the visitor's -- keyed on
that, every user on the site shared one bucket and ten logins from anyone
locked everyone out. The client IP has to come from a forwarding header,
and which header can be trusted depends on the proxy chain:

* ``CLIENT_IP_HEADER`` (e.g. ``CF-Connecting-IP``): a single header that the
  edge proxy always overwrites, so a client can't forge it. Render sits
  behind Cloudflare, which sets ``CF-Connecting-IP``; that's the default
  when running on Render (Render sets ``RENDER=true`` itself).
* ``TRUSTED_PROXY_HOPS`` (int): how many proxies append to
  ``X-Forwarded-For`` in front of the app. The client IP is that many
  entries from the *right*. Never the leftmost entry: proxies append, so a
  client can put anything it likes at the front of the list.
* Neither set (local dev, tests): the direct peer address.

GET /api/health/client-ip (admin token) shows what the app actually
receives, so the setting can be checked on the live service.
"""
from __future__ import annotations

import ipaddress
import os

from slowapi import Limiter
from slowapi.util import get_remote_address
from starlette.requests import Request

_ON_RENDER = os.environ.get("RENDER", "").lower() == "true"
CLIENT_IP_HEADER = os.environ.get("CLIENT_IP_HEADER") or ("CF-Connecting-IP" if _ON_RENDER else None)
TRUSTED_PROXY_HOPS = int(os.environ.get("TRUSTED_PROXY_HOPS") or (1 if _ON_RENDER else 0))


def _valid_ip(value: str | None) -> str | None:
    if not value:
        return None
    value = value.strip()
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        return None


def client_ip(
    request: Request,
    header: str | None = None,
    hops: int | None = None,
) -> str:
    """The caller's IP, per the trust rules in the module docstring.
    `header`/`hops` default to the configured values (overridable for tests)."""
    header = CLIENT_IP_HEADER if header is None else header
    hops = TRUSTED_PROXY_HOPS if hops is None else hops

    if header:
        ip = _valid_ip(request.headers.get(header))
        if ip:
            return ip

    if hops > 0:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            entries = [e.strip() for e in forwarded.split(",") if e.strip()]
            if len(entries) >= hops:
                ip = _valid_ip(entries[-hops])
                if ip:
                    return ip

    return get_remote_address(request) or "unknown"


def _rate_key(request: Request) -> str:
    return client_ip(request)


def user_or_ip_key(request: Request) -> str:
    """Per-user bucket for signed-in endpoints (set by the route's auth
    dependency on request.state), falling back to the client IP."""
    user_id = getattr(request.state, "rate_limit_user_id", None)
    if user_id:
        return f"user:{user_id}"
    return f"ip:{client_ip(request)}"


limiter = Limiter(key_func=_rate_key)
