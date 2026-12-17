"""Health endpoints.

GET /api/health is what Render's health check and the deploy job in CI
poll. It runs a real `SELECT 1` against the database, because the app's
worst outages were exactly the ones a shallow check misses: the app was up
and answering, but every query failed (see app/db.py). It returns 503 when
the database can't be reached, so Render won't route traffic to a broken
deploy and CI can fail the deploy.

A successful database check is cached for a few minutes. Render and the
keep-alive pingers hit this endpoint constantly; without the cache they'd
keep a serverless Postgres (Neon) awake around the clock, burning its free
compute hours. A failed check is never cached, and a fresh process always
checks for real on its first call, which is the one a deploy waits on.

`commit` (Render's RENDER_GIT_COMMIT) lets the deploy job confirm that the
version answering is the one it just deployed.
"""
from __future__ import annotations

import logging
import os
import secrets
import time

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session as DbSession

from app.config import ADMIN_TOKEN
from app.db import get_db
from app.engine.catalog import load_cities
from app.limiter import CLIENT_IP_HEADER, TRUSTED_PROXY_HOPS, client_ip

router = APIRouter()
logger = logging.getLogger("health")

DB_CHECK_TTL_SECONDS = int(os.environ.get("HEALTH_DB_CHECK_TTL_SECONDS", "600"))
_last_db_ok_at: float | None = None


def _check_database(db: DbSession) -> tuple[bool, float | None, bool]:
    """(ok, latency_ms, cached)."""
    global _last_db_ok_at
    now = time.monotonic()
    if _last_db_ok_at is not None and now - _last_db_ok_at < DB_CHECK_TTL_SECONDS:
        return True, None, True
    start = time.perf_counter()
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001
        _last_db_ok_at = None
        logger.error("health: database check failed: %s", type(exc).__name__)
        return False, None, False
    _last_db_ok_at = now
    return True, round((time.perf_counter() - start) * 1000, 1), False


def reset_db_check_cache() -> None:
    global _last_db_ok_at
    _last_db_ok_at = None


@router.get("/health")
def health(db: DbSession = Depends(get_db)):
    cities = load_cities()
    db_ok, db_latency_ms, cached = _check_database(db)
    body = {
        "status": "ok" if db_ok else "degraded",
        "database": "ok" if db_ok else "unreachable",
        "database_latency_ms": db_latency_ms,
        "database_check_cached": cached,
        "commit": os.environ.get("RENDER_GIT_COMMIT"),
        "cities_total": len(cities),
        "cities_available": sum(1 for c in cities if not c.coming_soon),
    }
    return JSONResponse(body, status_code=200 if db_ok else 503)


@router.get("/health/client-ip")
def client_ip_debug(request: Request, x_admin_token: str | None = Header(default=None)):
    """Shows which IP the rate limiter sees for this request and the raw
    forwarding headers behind it, so the CLIENT_IP_HEADER / TRUSTED_PROXY_HOPS
    settings can be checked against the live proxy chain. Admin only: it
    echoes request headers."""
    if not ADMIN_TOKEN:
        raise HTTPException(status_code=404, detail="not found")
    if not x_admin_token or not secrets.compare_digest(x_admin_token, ADMIN_TOKEN):
        raise HTTPException(status_code=401, detail="admin token required")
    return {
        "rate_limit_ip": client_ip(request),
        "peer": request.client.host if request.client else None,
        "x_forwarded_for": request.headers.get("x-forwarded-for"),
        "cf_connecting_ip": request.headers.get("cf-connecting-ip"),
        "true_client_ip": request.headers.get("true-client-ip"),
        "client_ip_header": CLIENT_IP_HEADER,
        "trusted_proxy_hops": TRUSTED_PROXY_HOPS,
    }
