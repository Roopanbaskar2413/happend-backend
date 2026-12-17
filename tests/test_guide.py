import pytest

from tests.conftest import signup


@pytest.fixture()
def client(client):
    """The guide is for signed-in users only, so every test here talks to it
    as one (tests/test_guide_limits.py covers the signed-out case)."""
    signup(client, email="guide-user@example.com")
    return client


def test_guide_chat_without_api_key_returns_503(client):
    res = client.post(
        "/api/guide/chat",
        json={
            "city": "pondicherry",
            "day": {"weekday": 0, "items": []},
            "contents": [{"role": "user", "parts": [{"text": "add the museum"}]}],
        },
    )
    assert res.status_code == 503


def test_guide_chat_never_surfaces_a_raw_rate_limit_error(client, monkeypatch):
    """Every model in the fallback chain is rate-limited — the guide must
    still answer in character (200 + canned reply), never a raw error."""
    from google.genai import errors

    from app.routers import guide as guide_module

    class _FakeModels:
        def generate_content(self, **kwargs):
            raise errors.ClientError(
                429, {"error": {"message": "quota exceeded", "status": "RESOURCE_EXHAUSTED"}}
            )

    class _FakeClient:
        def __init__(self, api_key=None):
            self.models = _FakeModels()

    monkeypatch.setattr(guide_module, "GEMINI_API_KEY", "fake-key-for-test")
    monkeypatch.setattr(guide_module, "Client", _FakeClient)
    monkeypatch.setattr(guide_module, "_model_cooldowns", {})
    # These tests simulate "every model in the chain fails" using only a
    # fake Gemini client -- without this, a real GROQ_API_KEY/
    # OPENROUTER_API_KEY in the environment would let the chain fall
    # through to a real network call instead, breaking the test's premise.
    monkeypatch.setattr(guide_module, "GROQ_API_KEY", None)
    monkeypatch.setattr(guide_module, "OPENROUTER_API_KEY", None)

    res = client.post(
        "/api/guide/chat",
        json={
            "city": "pondicherry",
            "day": {"weekday": 0, "items": []},
            "contents": [{"role": "user", "parts": [{"text": "add the museum"}]}],
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["reply"] == guide_module.FALLBACK_REPLY
    assert "429" not in body["reply"]
    assert "quota" not in body["reply"].lower()
    assert "rate" not in body["reply"].lower()


def test_guide_chat_falls_through_to_next_model_on_non_rate_limit_error(client, monkeypatch):
    """If the first model fails for any reason (not just 429 -- e.g. a model
    name not available on this key's tier), the guide must still try the
    next model in the chain instead of giving up immediately."""
    from google.genai import errors, types

    from app.routers import guide as guide_module

    call_log = []

    class _FakeModels:
        def generate_content(self, *, model, **kwargs):
            call_log.append(model)
            if model == guide_module._model_chain()[0][1]:
                raise errors.ClientError(404, {"error": {"message": "model not found", "status": "NOT_FOUND"}})
            return types.GenerateContentResponse(
                candidates=[
                    types.Candidate(
                        content=types.Content(role="model", parts=[types.Part(text="Sure, here you go!")])
                    )
                ]
            )

    class _FakeClient:
        def __init__(self, api_key=None):
            self.models = _FakeModels()

    monkeypatch.setattr(guide_module, "GEMINI_API_KEY", "fake-key-for-test")
    monkeypatch.setattr(guide_module, "Client", _FakeClient)
    monkeypatch.setattr(guide_module, "_model_cooldowns", {})
    # These tests simulate "every model in the chain fails" using only a
    # fake Gemini client -- without this, a real GROQ_API_KEY/
    # OPENROUTER_API_KEY in the environment would let the chain fall
    # through to a real network call instead, breaking the test's premise.
    monkeypatch.setattr(guide_module, "GROQ_API_KEY", None)
    monkeypatch.setattr(guide_module, "OPENROUTER_API_KEY", None)

    res = client.post(
        "/api/guide/chat",
        json={
            "city": "pondicherry",
            "day": {"weekday": 0, "items": []},
            "contents": [{"role": "user", "parts": [{"text": "hi"}]}],
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["reply"] == "Sure, here you go!"
    assert len(call_log) == 2  # first model failed, second one answered


def test_guide_chat_returns_suggested_places_from_find_open_after(client, monkeypatch):
    """The final response must carry the actual find_open_after results as
    structured suggested_places -- the frontend renders these as clickable
    cards instead of trusting the model's prose to list them correctly."""
    from google.genai import types

    from app.routers import guide as guide_module

    call_count = {"n": 0}

    class _FakeModels:
        def generate_content(self, *, model, **kwargs):
            call_count["n"] += 1
            if call_count["n"] == 1:
                return types.GenerateContentResponse(
                    candidates=[
                        types.Candidate(
                            content=types.Content(
                                role="model",
                                parts=[
                                    types.Part(
                                        function_call=types.FunctionCall(
                                            id="c1", name="find_open_after", args={"time": "22:00"}
                                        )
                                    )
                                ],
                            )
                        )
                    ]
                )
            return types.GenerateContentResponse(
                candidates=[
                    types.Candidate(
                        content=types.Content(
                            role="model", parts=[types.Part(text="Here's what's open — tap one!")]
                        )
                    )
                ]
            )

    class _FakeClient:
        def __init__(self, api_key=None):
            self.models = _FakeModels()

    monkeypatch.setattr(guide_module, "GEMINI_API_KEY", "fake-key-for-test")
    monkeypatch.setattr(guide_module, "Client", _FakeClient)
    monkeypatch.setattr(guide_module, "_model_cooldowns", {})
    # These tests simulate "every model in the chain fails" using only a
    # fake Gemini client -- without this, a real GROQ_API_KEY/
    # OPENROUTER_API_KEY in the environment would let the chain fall
    # through to a real network call instead, breaking the test's premise.
    monkeypatch.setattr(guide_module, "GROQ_API_KEY", None)
    monkeypatch.setattr(guide_module, "OPENROUTER_API_KEY", None)

    res = client.post(
        "/api/guide/chat",
        json={
            "city": "pondicherry",
            "day": {"weekday": 0, "items": []},
            "contents": [{"role": "user", "parts": [{"text": "anywhere open after 10pm"}]}],
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["reply"] == "Here's what's open — tap one!"
    suggestions = body["suggested_places"]
    assert suggestions is not None and len(suggestions) > 0
    names = {s["name"] for s in suggestions}
    assert "Promenade (Rock) Beach" in names
    beach = next(s for s in suggestions if s["name"] == "Promenade (Rock) Beach")
    assert beach["closes_at"] == "23:59"
    assert beach["kind"] == "place"


def test_find_place_matches_food_by_meal_type():
    """Regression test for a real bug: querying "breakfast" (the natural way
    a user asks -- "recommend a breakfast place") matched zero food entries,
    because food's search haystack only included name/price_band, never
    `meals`. Nothing in the catalog has the literal word "breakfast" in its
    name, so the guide had nothing to work with despite real matches existing."""
    from app.engine.catalog import load_catalog
    from app.routers.guide import _find_place

    catalog = load_catalog("pondicherry")
    for meal in ("breakfast", "lunch", "dinner", "snack"):
        results = _find_place(catalog, meal)
        assert results, f"expected at least one match for {meal!r}"
        assert all(r["kind"] == "meal" for r in results)


def test_find_open_after_matches_manually_verified_ground_truth():
    """Cross-checked against the real Pondicherry catalog: at 22:00 on a day
    with no closures, exactly these 8 attractions genuinely fit a full visit
    before closing (Promenade Beach 24h, FFC Arena and five 60-min turfs
    closing 23:00/23:59). "Rooftop bar / live music night" is deliberately
    excluded here even though it's still "open" at 22:00 -- it needs a full
    120-minute visit but only 60 minutes remain before its 23:00 close, so a
    real visit wouldn't actually fit. Pinned so a future catalog edit or
    logic change that silently drops/adds one gets caught."""
    from app.engine.catalog import load_catalog
    from app.routers.guide import _find_open_after

    catalog = load_catalog("pondicherry")
    result = _find_open_after(catalog, weekday=0, time_str="22:00")

    attraction_names = {a["name"] for a in result["attractions"]}
    assert attraction_names == {
        "Promenade (Rock) Beach",
        "FFC Arena - Cricket & Football Turf",
        "K7 Sports Hub",
        "Eagle Turf",
        "HTZee - Hitterz Turf Zone",
        "SRC Turf",
        "AR Sports-Verse",
        "Unity Park Turf",
    }


def test_find_open_after_excludes_a_place_whose_full_duration_would_not_fit():
    """The exact bug caught live: a place technically "open" at the
    reference time but whose required duration runs past its close time
    must not be recommended as if it fits."""
    from app.engine.catalog import load_catalog
    from app.routers.guide import _find_open_after

    catalog = load_catalog("pondicherry")
    result = _find_open_after(catalog, weekday=0, time_str="22:00")
    names = {a["name"] for a in result["attractions"]}
    assert "Rooftop bar / live music night" not in names


def test_find_open_after_excludes_places_closing_exactly_at_the_boundary():
    from app.engine.catalog import load_catalog
    from app.routers.guide import _find_open_after

    catalog = load_catalog("pondicherry")
    result = _find_open_after(catalog, weekday=0, time_str="22:00")
    all_names = {a["name"] for a in result["attractions"]} | {r["name"] for r in result["restaurants"]}
    # These close at exactly 22:00 in the catalog -- not open "at or after" 10pm.
    assert "Baker Street" not in all_names
    assert "Global Sports Badminton Court" not in all_names


def test_guide_chat_accumulates_suggestions_across_multiple_tool_calls(client, monkeypatch):
    """The model is allowed to call find_place/find_open_after 2-3 times in
    one turn (e.g. a broad search, then a narrower one), and its final text
    can reference results from any of them. Regression test for a real bug:
    suggested_places used to keep only the LAST call's results, so a place
    named in the text from an earlier call had no matching clickable chip."""
    from google.genai import types

    from app.routers import guide as guide_module

    call_count = {"n": 0}

    def _function_call_response(name, args, call_id):
        return types.GenerateContentResponse(
            candidates=[
                types.Candidate(
                    content=types.Content(
                        role="model",
                        parts=[types.Part(function_call=types.FunctionCall(id=call_id, name=name, args=args))],
                    )
                )
            ]
        )

    class _FakeModels:
        def generate_content(self, *, model, **kwargs):
            call_count["n"] += 1
            if call_count["n"] == 1:
                return _function_call_response("find_place", {"query": "beach"}, "c1")
            if call_count["n"] == 2:
                return _function_call_response("find_place", {"query": "museum"}, "c2")
            return types.GenerateContentResponse(
                candidates=[
                    types.Candidate(
                        content=types.Content(role="model", parts=[types.Part(text="Found a few — take a look!")])
                    )
                ]
            )

    class _FakeClient:
        def __init__(self, api_key=None):
            self.models = _FakeModels()

    monkeypatch.setattr(guide_module, "GEMINI_API_KEY", "fake-key-for-test")
    monkeypatch.setattr(guide_module, "Client", _FakeClient)
    monkeypatch.setattr(guide_module, "_model_cooldowns", {})
    # These tests simulate "every model in the chain fails" using only a
    # fake Gemini client -- without this, a real GROQ_API_KEY/
    # OPENROUTER_API_KEY in the environment would let the chain fall
    # through to a real network call instead, breaking the test's premise.
    monkeypatch.setattr(guide_module, "GROQ_API_KEY", None)
    monkeypatch.setattr(guide_module, "OPENROUTER_API_KEY", None)

    res = client.post(
        "/api/guide/chat",
        json={
            "city": "pondicherry",
            "day": {"weekday": 0, "items": []},
            "contents": [{"role": "user", "parts": [{"text": "what's good here"}]}],
        },
    )
    assert res.status_code == 200
    body = res.json()
    names = {s["name"] for s in body["suggested_places"]}
    assert "Promenade (Rock) Beach" in names
    assert "Pondicherry Museum" in names


def test_find_stay_matches_by_area():
    from app.engine.catalog import load_catalog
    from app.routers.guide import _find_stay

    catalog = load_catalog("pondicherry")
    results = _find_stay(catalog, "white_town")
    assert results, "expected at least one stay match for 'white_town'"
    assert all("white_town" in r["area"] for r in results)


def test_guide_chat_runs_parallel_specialist_tool_calls(client, monkeypatch):
    """When the model proposes more than one specialist tool call in a
    single turn (real Gemini/OpenAI "parallel function calling"), the guide
    must execute all of them -- not just the first -- and merge every
    specialist's results into the final response."""
    from google.genai import types

    from app.routers import guide as guide_module

    call_count = {"n": 0}

    def _parallel_call_response():
        return types.GenerateContentResponse(
            candidates=[
                types.Candidate(
                    content=types.Content(
                        role="model",
                        parts=[
                            types.Part(
                                function_call=types.FunctionCall(
                                    id="c1", name="find_place", args={"query": "beach"}
                                )
                            ),
                            types.Part(
                                function_call=types.FunctionCall(
                                    id="c2", name="find_stay", args={"query": "white_town"}
                                )
                            ),
                        ],
                    )
                )
            ]
        )

    class _FakeModels:
        def generate_content(self, *, model, **kwargs):
            call_count["n"] += 1
            if call_count["n"] == 1:
                return _parallel_call_response()
            return types.GenerateContentResponse(
                candidates=[
                    types.Candidate(
                        content=types.Content(
                            role="model", parts=[types.Part(text="Here's a spot and a place to stay!")]
                        )
                    )
                ]
            )

    class _FakeClient:
        def __init__(self, api_key=None):
            self.models = _FakeModels()

    monkeypatch.setattr(guide_module, "GEMINI_API_KEY", "fake-key-for-test")
    monkeypatch.setattr(guide_module, "Client", _FakeClient)
    monkeypatch.setattr(guide_module, "_model_cooldowns", {})
    monkeypatch.setattr(guide_module, "GROQ_API_KEY", None)
    monkeypatch.setattr(guide_module, "OPENROUTER_API_KEY", None)

    res = client.post(
        "/api/guide/chat",
        json={
            "city": "pondicherry",
            "day": {"weekday": 0, "items": []},
            "contents": [{"role": "user", "parts": [{"text": "where should I stay and what's nearby"}]}],
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["reply"] == "Here's a spot and a place to stay!"
    place_names = {s["name"] for s in body["suggested_places"]}
    assert "Promenade (Rock) Beach" in place_names
    stay_names = {s["name"] for s in body["suggested_stays"]}
    assert "Zostel Pondicherry" in stay_names
    # Both function_calls from the same turn must have been answered --
    # one function_response per call, in one follow-up Content, not just
    # the first call's.
    follow_up = body["contents"][-2]
    response_names = {p["function_response"]["name"] for p in follow_up["parts"]}
    assert response_names == {"find_place", "find_stay"}


def test_guide_chat_rejects_unknown_city(client, monkeypatch):
    monkeypatch.setattr("app.routers.guide.GEMINI_API_KEY", "fake-key-for-test")
    res = client.post(
        "/api/guide/chat",
        json={
            "city": "atlantis",
            "day": {"weekday": 0, "items": []},
            "contents": [{"role": "user", "parts": [{"text": "add the museum"}]}],
        },
    )
    assert res.status_code == 404


def test_guide_tries_next_model_when_gemini_returns_no_candidates(client, monkeypatch):
    """A safety-blocked or empty Gemini response has no candidates. That used
    to raise IndexError, which skipped every remaining model in the chain and
    went straight to the canned "swamped" reply."""
    from google.genai import types

    from app.routers import guide as guide_module

    call_log = []

    class _FakeModels:
        def generate_content(self, *, model, **kwargs):
            call_log.append(model)
            if len(call_log) == 1:
                return types.GenerateContentResponse(candidates=[])
            return types.GenerateContentResponse(
                candidates=[types.Candidate(content=types.Content(role="model", parts=[types.Part(text="Got it!")]))]
            )

    class _FakeClient:
        def __init__(self, api_key=None):
            self.models = _FakeModels()

    monkeypatch.setattr(guide_module, "GEMINI_API_KEY", "fake-key-for-test")
    monkeypatch.setattr(guide_module, "Client", _FakeClient)
    monkeypatch.setattr(guide_module, "_model_cooldowns", {})
    monkeypatch.setattr(guide_module, "GROQ_API_KEY", None)
    monkeypatch.setattr(guide_module, "OPENROUTER_API_KEY", None)

    res = client.post(
        "/api/guide/chat",
        json={
            "city": "pondicherry",
            "day": {"weekday": 0, "items": []},
            "contents": [{"role": "user", "parts": [{"text": "hi"}]}],
        },
    )
    assert res.status_code == 200
    assert res.json()["reply"] == "Got it!"
    assert len(call_log) == 2
