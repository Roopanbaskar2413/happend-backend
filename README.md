# happend-backend

Backend for Happend, a trip planner for day-by-day itineraries. Two things make up the actual planning logic:

- **The itinerary engine** (`app/engine/`): a deterministic, rule-based planner. It builds and re-plans a day's itinerary against a fixed catalog of places, food, and stays, checking real opening hours, closed days, and travel time — no LLM involved. This also handles live disruptions (running late, bad weather, a place turning out to be closed, etc.) by re-running the same deterministic logic against the current state.
- **The AI Guide** (`app/routers/guide.py`): a conversational layer on top, backed by an LLM with function-calling. It can look up places in the catalog and suggest changes, but it never edits the itinerary directly — mutating actions (add/remove/reorder a stop) are handed back to the frontend as a proposed action, which applies the same feasibility checks the deterministic engine already uses before anything actually changes.

## Stack

- **FastAPI** (Python), **SQLAlchemy** ORM
- **PostgreSQL** in production (via `DATABASE_URL`), SQLite locally if that's unset
- **Gemini** for the AI Guide's primary model, with **Groq** and **OpenRouter** as fallback providers (see below)

## Running locally

```
pip install -r requirements.txt
pytest                                    # run the test suite
uvicorn app.main:app --reload             # run the API
```

No database setup step is needed: on startup the app runs its Alembic migrations (`migrations/`), which build an empty database or bring an existing one up to date. To change the schema, edit `app/orm.py`, then run `alembic revision --autogenerate -m "what changed"` and commit the new file in `migrations/versions/`. `tests/test_migrations.py` fails if the models and the migrations ever disagree.

### Environment variables

Everything below is optional in the sense that the app starts without it — the feature it gates just degrades gracefully (falls back to SQLite, skips sending email, returns 503 for the Guide, etc.) rather than crashing.

| Variable | Used for |
|---|---|
| `DATABASE_URL` | Postgres connection string. Without it, falls back to a local SQLite file. |
| `GEMINI_API_KEY` / `GEMINI_MODEL` | AI Guide's primary model. Without the key, `/api/guide/chat` returns 503. |
| `GROQ_API_KEY` / `GROQ_MODEL` | AI Guide fallback provider. Skipped if unset. |
| `OPENROUTER_API_KEY` / `OPENROUTER_MODEL` | AI Guide fallback provider. Skipped if unset. |
| `RESEND_API_KEY` / `EMAIL_FROM` | Sending verification/reset emails. Without the key, emails are logged instead of sent. |
| `R2_ACCOUNT_ID` / `R2_ACCESS_KEY_ID` / `R2_SECRET_ACCESS_KEY` / `R2_BUCKET_NAME` | Trip-memory photo storage (Cloudflare R2). Without these, falls back to local disk — fine for dev, not for most hosts with an ephemeral filesystem. |
| `FRONTEND_URL` | Where emailed verify/reset links point. |
| `CORS_ORIGINS` | Comma-separated allowed origins. |
| `COOKIE_SECURE` / `COOKIE_SAMESITE` | Cookie flags — need adjusting if frontend and backend aren't on the same origin. |
| `ADMIN_TOKEN` | Shared secret for admin endpoints (`X-Admin-Token` header). Without it, those endpoints return 404. |
| `CLIENT_IP_HEADER` / `TRUSTED_PROXY_HOPS` | Where rate limits read the visitor's IP behind a proxy. On Render (`RENDER=true`) they default to `CF-Connecting-IP` and 1 hop. Check with `GET /api/health/client-ip`. |
| `HEALTH_DB_CHECK_TTL_SECONDS` | How long a successful database check in `/api/health` is reused (default 600). |

## Running in production

- **Health check:** `GET /api/health` runs `SELECT 1` against the database and returns 503 if it fails. Render's health check and the CI deploy job both use it. It also reports the running commit.
- **Deploys:** the CI deploy job calls Render's deploy hook, then waits (`scripts/wait_for_deploy.py`) until `/api/health` is healthy on the commit just pushed. A deploy that doesn't build, doesn't start or can't reach the database fails the job instead of showing green.
- **Request IDs:** every response has an `X-Request-ID` header, and every log line during that request carries the same id. Unhandled errors return `{"detail": "internal server error", "request_id": ...}`, so a user's error can be matched to its log lines.
- **Rate limits:** keyed on the real client IP behind Render's proxy (never the client-supplied left end of `X-Forwarded-For`). The AI Guide is limited per account instead: 30 messages an hour and 150 a day.
- **AI Guide limits:** signed-in users only; a message can be at most 2,000 characters and a conversation at most 60 turns.

## AI Guide reliability work

The Guide depends on a third-party LLM with its own rate limits, which has caused real outages before (a model's free-tier daily quota running out with no fallback). Three pieces address that:

- **Eval harness** (`tests/evals/`) — a small, checklist-based eval set run against the real API (not mocked), checking the Guide never invents a place outside the catalog, respects explicit constraints, and never hands back a tool call with an id that doesn't actually exist. See `tests/evals/README.md` for how to run it and what it checks.
- **Observability** — every call to the model and every tool dispatch (`find_place`, `find_open_after`, and the client-executed add/remove/reorder actions) logs its latency and token/result cost. Enough to answer "where does the Guide spend time or money," not a full tracing system.
- **Cross-provider fallback chain** — Gemini has 3 model variants in its own fallback chain, but they all share one quota pool, so they can and do run out together. Groq and OpenRouter are genuinely separate providers with their own quota, tried in that order once Gemini is exhausted. Both speak the OpenAI chat-completions format, not Gemini's, so `guide.py` translates at the edges only; the rest of the Guide's logic doesn't know or care which provider actually answered.
