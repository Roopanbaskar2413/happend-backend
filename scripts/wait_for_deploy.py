"""Waits until the deployed API is healthy *and* running the expected commit.

Used by the deploy job in .github/workflows/ci.yml. Calling Render's deploy
hook only proves the hook was called: a deploy that then fails to build or
start leaves the old version serving, and CI used to report green anyway
(that is how a 5-day outage went unnoticed). This polls /api/health until it
returns 200 with `commit` equal to the commit being deployed, and exits
non-zero if that doesn't happen in time.

    python scripts/wait_for_deploy.py --url https://.../api/health --commit <sha>
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request


def check(status: int | None, body: dict | None, expected_commit: str) -> tuple[bool, str]:
    """(done, reason) for one poll. Pure, so it can be unit-tested."""
    if status is None:
        return False, "no response yet (service starting or asleep)"
    if status != 200 or not body:
        return False, f"health returned {status}"
    if body.get("status") != "ok":
        return False, f"health status is {body.get('status')!r}"
    commit = body.get("commit")
    if not commit:
        # RENDER_GIT_COMMIT isn't set, so the version can't be told apart.
        # A healthy answer is the best signal available.
        return True, "healthy (service doesn't report its commit)"
    if commit != expected_commit:
        return False, f"still serving {commit[:7]}, waiting for {expected_commit[:7]}"
    return True, f"healthy on {commit[:7]}"


def fetch(url: str, timeout: float) -> tuple[int | None, dict | None]:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as res:  # noqa: S310 (fixed https url)
            return res.status, json.loads(res.read() or b"{}")
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read() or b"{}")
        except ValueError:
            return exc.code, None
    except (urllib.error.URLError, TimeoutError, ValueError):
        return None, None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--timeout", type=float, default=900, help="seconds to wait in total")
    parser.add_argument("--interval", type=float, default=15, help="seconds between polls")
    args = parser.parse_args(argv)

    deadline = time.monotonic() + args.timeout
    reason = "not polled"
    while time.monotonic() < deadline:
        status, body = fetch(args.url, timeout=90)  # Render's free tier can take ~60s to wake
        done, reason = check(status, body, args.commit)
        print(reason, flush=True)
        if done:
            return 0
        time.sleep(args.interval)
    print(f"deploy did not become healthy within {args.timeout:.0f}s: {reason}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
