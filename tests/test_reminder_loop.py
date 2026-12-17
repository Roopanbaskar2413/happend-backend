import asyncio

import app.main as main_module


def test_reminder_loop_survives_a_failed_run(monkeypatch):
    """One failing check (say a dropped DB connection) used to raise out of
    the loop and end the background task for good -- no reminder went out
    again until the next deploy. It must log and keep going."""
    calls = {"n": 0}

    def flaky_check():
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("db connection dropped")
        return 0

    monkeypatch.setattr(main_module, "_run_reminder_check", flaky_check)
    monkeypatch.setattr(main_module, "REMINDER_CHECK_INTERVAL_SECONDS", 0)

    async def run_briefly():
        task = asyncio.create_task(main_module._reminder_loop())
        for _ in range(50):
            await asyncio.sleep(0.01)
            if calls["n"] >= 3:
                break
        alive = not task.done()
        task.cancel()
        return alive

    assert asyncio.run(run_briefly()) is True
    assert calls["n"] >= 3  # kept checking after the failure
