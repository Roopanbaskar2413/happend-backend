"""The CI deploy step only passes once the new commit is live and healthy."""
import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "wait_for_deploy", Path(__file__).resolve().parent.parent / "scripts" / "wait_for_deploy.py"
)
wfd = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(wfd)

SHA = "a" * 40


def test_waits_while_service_is_unreachable():
    assert wfd.check(None, None, SHA)[0] is False


def test_waits_while_database_is_down():
    done, reason = wfd.check(503, {"status": "degraded"}, SHA)
    assert not done and "503" in reason


def test_waits_while_old_commit_is_still_serving():
    done, reason = wfd.check(200, {"status": "ok", "commit": "b" * 40}, SHA)
    assert not done and "still serving" in reason


def test_done_when_new_commit_is_healthy():
    assert wfd.check(200, {"status": "ok", "commit": SHA}, SHA)[0] is True


def test_healthy_without_commit_info_counts_as_done():
    assert wfd.check(200, {"status": "ok", "commit": None}, SHA)[0] is True


def test_main_fails_when_deploy_never_becomes_healthy(monkeypatch, capsys):
    monkeypatch.setattr(wfd, "fetch", lambda url, timeout: (200, {"status": "ok", "commit": "b" * 40}))
    monkeypatch.setattr(wfd.time, "sleep", lambda s: None)
    code = wfd.main(["--url", "https://x/api/health", "--commit", SHA, "--timeout", "0.05", "--interval", "0"])
    assert code == 1
    assert "did not become healthy" in capsys.readouterr().err


def test_main_succeeds_once_the_new_commit_answers(monkeypatch):
    answers = iter([(None, None), (200, {"status": "ok", "commit": "b" * 40}), (200, {"status": "ok", "commit": SHA})])
    monkeypatch.setattr(wfd, "fetch", lambda url, timeout: next(answers))
    monkeypatch.setattr(wfd.time, "sleep", lambda s: None)
    assert wfd.main(["--url", "https://x/api/health", "--commit", SHA, "--interval", "0"]) == 0
