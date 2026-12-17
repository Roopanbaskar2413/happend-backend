import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from app.config import CORS_ORIGINS
from app.db import SessionLocal, init_db
from app.limiter import limiter
from app.reminders import send_due_reminders
from app.request_context import REQUEST_ID_HEADER, RequestIdMiddleware, install_log_record_factory
from app.routers import (
    amenities,
    auth,
    cities,
    food,
    guide,
    health,
    memories,
    options,
    places,
    plan,
    replan,
    saved_plans,
    search,
    stays,
    travel,
)

install_log_record_factory()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s [%(request_id)s] %(message)s")
logger = logging.getLogger("reminders")
REMINDER_CHECK_INTERVAL_SECONDS = 3600  # once an hour is plenty for a "days before" reminder


def _run_reminder_check() -> int:
    db = SessionLocal()
    try:
        return send_due_reminders(db)
    finally:
        db.close()


async def _reminder_loop():
    while True:
        try:
            # Blocking DB work runs in a worker thread so it never stalls the
            # event loop that's serving requests.
            sent = await asyncio.to_thread(_run_reminder_check)
            if sent:
                logger.info("reminder loop: sent %d reminder(s)", sent)
        except Exception:  # noqa: BLE001
            # One bad run (a dropped DB connection, a provider error) must not
            # end the loop -- an uncaught exception here used to kill the task
            # silently, and no reminder went out again until the next restart.
            logger.exception("reminder loop: check failed, retrying next interval")
        await asyncio.sleep(REMINDER_CHECK_INTERVAL_SECONDS)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    task = asyncio.create_task(_reminder_loop())
    yield
    task.cancel()


app = FastAPI(title="Happend API", lifespan=lifespan)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# Added before CORS so CORS wraps it: even the JSON 500 this middleware
# returns for an unhandled error gets CORS headers, so the browser can read
# the request id out of it.
app.add_middleware(RequestIdMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=[REQUEST_ID_HEADER],
)

app.include_router(auth.router, prefix="/api")
app.include_router(health.router, prefix="/api")
app.include_router(cities.router, prefix="/api")
app.include_router(options.router, prefix="/api")
app.include_router(places.router, prefix="/api")
app.include_router(amenities.router, prefix="/api")
app.include_router(search.router, prefix="/api")
app.include_router(stays.router, prefix="/api")
app.include_router(food.router, prefix="/api")
app.include_router(travel.router, prefix="/api")
app.include_router(plan.router, prefix="/api")
app.include_router(replan.router, prefix="/api")
app.include_router(saved_plans.router, prefix="/api")
app.include_router(memories.router, prefix="/api")
app.include_router(guide.router, prefix="/api")
