"""The AI guide is for signed-in users, with a per-account rate limit and
caps on how big one request can be."""
import pytest

from app.routers import guide as guide_module
from tests.conftest import signup


def _payload(text="add the museum", turns=None):
    return {
        "city": "pondicherry",
        "day": {"weekday": 0, "items": []},
        "contents": turns if turns is not None else [{"role": "user", "parts": [{"text": text}]}],
    }


@pytest.fixture()
def no_llm(monkeypatch):
    """Fails the test if a request ever reaches the model."""

    class _NoClient:
        def __init__(self, api_key=None):
            raise AssertionError("the model must not be called")

    monkeypatch.setattr(guide_module, "GEMINI_API_KEY", "fake-key-for-test")
    monkeypatch.setattr(guide_module, "Client", _NoClient)


def test_signed_out_users_get_401_and_no_model_call(client, no_llm):
    res = client.post("/api/guide/chat", json=_payload())
    assert res.status_code == 401
    assert res.json()["detail"] == "Sign in to chat with the AI guide."


def test_message_over_the_size_limit_is_rejected_before_the_model(client, no_llm):
    signup(client)
    res = client.post("/api/guide/chat", json=_payload("x" * (guide_module.MAX_USER_MESSAGE_CHARS + 1)))
    assert res.status_code == 413
    assert isinstance(res.json()["detail"], str)  # the frontend shows detail as text


def test_conversation_with_too_many_turns_is_rejected(client, no_llm):
    signup(client)
    turns = [{"role": "user", "parts": [{"text": "hi"}]}] * (guide_module.MAX_CONVERSATION_TURNS + 1)
    assert client.post("/api/guide/chat", json=_payload(turns=turns)).status_code == 413


def test_oversized_conversation_payload_is_rejected(client, no_llm):
    signup(client)
    bulky = {"role": "model", "parts": [{"text": "y" * 40_000}]}
    turns = [bulky] * 4 + [{"role": "user", "parts": [{"text": "and now?"}]}]
    assert client.post("/api/guide/chat", json=_payload(turns=turns)).status_code == 413


def test_day_with_too_many_items_is_rejected(client, no_llm):
    signup(client)
    item = {"id": "a", "title": "a", "kind": "place", "status": "ok", "start": "10:00", "end": "11:00"}
    body = _payload()
    body["day"]["items"] = [item] * (guide_module.MAX_DAY_ITEMS + 1)
    assert client.post("/api/guide/chat", json=body).status_code == 413


def test_message_at_the_limit_is_accepted(client, monkeypatch):
    signup(client)
    monkeypatch.setattr(guide_module, "GEMINI_API_KEY", None)  # 503 = got past every check
    res = client.post("/api/guide/chat", json=_payload("x" * guide_module.MAX_USER_MESSAGE_CHARS))
    assert res.status_code == 503


def test_rate_limit_is_per_account_not_per_ip(client, monkeypatch):
    # No API key: each allowed call ends in a quick 503, which still counts.
    monkeypatch.setattr(guide_module, "GEMINI_API_KEY", None)
    signup(client, email="heavy@example.com")
    hourly = int(guide_module.GUIDE_RATE_LIMIT.split("/")[0])
    for _ in range(hourly):
        assert client.post("/api/guide/chat", json=_payload()).status_code == 503
    assert client.post("/api/guide/chat", json=_payload()).status_code == 429

    # Same IP (the test client), different account: its own budget.
    client.cookies.clear()
    signup(client, email="light@example.com")
    assert client.post("/api/guide/chat", json=_payload()).status_code == 503
