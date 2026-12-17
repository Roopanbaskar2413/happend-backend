from tests.conftest import signup, item

SAMPLE_PLAN = {
    "city": "pondicherry",
    "arrival_date": "2026-10-01",
    "departure_date": "2026-10-03",
    "itinerary": {"days": [{"date": "2026-10-01", "weekday": 3, "items": []}]},
    "plan_request": {"origin_city": "Chennai"},
}


def test_save_plan_requires_auth(client):
    res = client.post("/api/saved-plans", json=SAMPLE_PLAN)
    assert res.status_code == 401


def test_save_and_list_plan(client):
    signup(client)
    saved = client.post("/api/saved-plans", json=SAMPLE_PLAN)
    assert saved.status_code == 200
    assert saved.json()["city"] == "pondicherry"

    listed = client.get("/api/saved-plans")
    assert listed.status_code == 200
    assert len(listed.json()) == 1


def test_get_plan_not_owner_returns_404(client):
    signup(client, email="owner@example.com")
    saved = client.post("/api/saved-plans", json=SAMPLE_PLAN).json()

    # A second, independent identity (fresh cookie jar, same test DB) shouldn't see it.
    from fastapi.testclient import TestClient
    from app.main import app

    with TestClient(app) as stranger:
        signup(stranger, email="stranger@example.com")
        res = stranger.get(f"/api/saved-plans/{saved['id']}")
        assert res.status_code == 404


def test_update_plan_requires_edit_permission(client):
    signup(client, email="owner2@example.com")
    saved = client.post("/api/saved-plans", json=SAMPLE_PLAN).json()

    new_itinerary = {"days": [{"date": "2026-10-01", "weekday": 3, "items": [item("x")]}]}
    res = client.put(f"/api/saved-plans/{saved['id']}", json={"itinerary": new_itinerary})
    assert res.status_code == 200
    assert res.json()["id"] == saved["id"]

    detail = client.get(f"/api/saved-plans/{saved['id']}").json()
    assert detail["itinerary"] == new_itinerary
    assert detail["is_owner"] is True
    assert detail["can_edit"] is True


def test_delete_plan(client):
    signup(client)
    saved = client.post("/api/saved-plans", json=SAMPLE_PLAN).json()
    res = client.delete(f"/api/saved-plans/{saved['id']}")
    assert res.status_code == 200
    assert client.get(f"/api/saved-plans/{saved['id']}").status_code == 404


def test_delete_plan_with_a_share_does_not_fail(client):
    # Regression test: a plan with dependent rows (PlanShare here) must have
    # those deleted before the plan itself, or Postgres's real foreign-key
    # enforcement rejects the parent delete (see test_memories.py's matching
    # regression test for the same class of bug with Memory).
    signup(client, email="owner@example.com")
    saved = client.post("/api/saved-plans", json=SAMPLE_PLAN).json()
    share = client.post(
        f"/api/saved-plans/{saved['id']}/shares", json={"email": "friend@example.com"}
    ).json()
    assert share["id"]

    res = client.delete(f"/api/saved-plans/{saved['id']}")
    assert res.status_code == 200
    assert client.get(f"/api/saved-plans/{saved['id']}").status_code == 404


def test_delete_plan_with_a_memory_does_not_fail(client):
    signup(client)
    saved = client.post("/api/saved-plans", json=SAMPLE_PLAN).json()
    client.patch(f"/api/saved-plans/{saved['id']}/status", json={"status": "completed"})
    memory = client.post("/api/memories", json={"saved_plan_id": saved["id"]}).json()
    client.post(f"/api/memories/{memory['id']}/stories", json={"text": "hi"})

    res = client.delete(f"/api/saved-plans/{saved['id']}")
    assert res.status_code == 200
    assert client.get(f"/api/memories/{memory['id']}").status_code == 404


# --- Input validation and the admin endpoint --------------------------------


def test_check_reminders_is_off_without_an_admin_token(client, monkeypatch):
    from app.routers import saved_plans as saved_plans_module

    monkeypatch.setattr(saved_plans_module, "ADMIN_TOKEN", None)
    assert client.post("/api/saved-plans/check-reminders").status_code == 404


def test_check_reminders_needs_the_right_admin_token(client, monkeypatch):
    from app.routers import saved_plans as saved_plans_module

    monkeypatch.setattr(saved_plans_module, "ADMIN_TOKEN", "s3cret-token")
    assert client.post("/api/saved-plans/check-reminders").status_code == 401
    wrong = client.post("/api/saved-plans/check-reminders", headers={"X-Admin-Token": "nope"})
    assert wrong.status_code == 401
    right = client.post("/api/saved-plans/check-reminders", headers={"X-Admin-Token": "s3cret-token"})
    assert right.status_code == 200
    assert right.json() == {"reminders_sent": 0}


def test_save_rejects_malformed_dates(client):
    signup(client)
    res = client.post("/api/saved-plans", json=dict(SAMPLE_PLAN, arrival_date="garbage"))
    assert res.status_code == 422


def test_save_rejects_departure_before_arrival(client):
    signup(client)
    res = client.post(
        "/api/saved-plans", json=dict(SAMPLE_PLAN, arrival_date="2026-10-05", departure_date="2026-10-01")
    )
    assert res.status_code == 422


def test_save_rejects_an_itinerary_that_isnt_one(client):
    signup(client)
    res = client.post("/api/saved-plans", json=dict(SAMPLE_PLAN, itinerary={"days": [{"date": "x"}]}))
    assert res.status_code == 422


def test_save_and_update_reject_javascript_links(client):
    """Itineraries come back from the client and their links are rendered as
    <a href>, so a "javascript:" link would run in whoever clicks it."""
    signup(client)
    evil = {
        "days": [
            {
                "date": "2026-10-01",
                "weekday": 3,
                "items": [item("x", booking_url="javascript:alert(document.cookie)")],
            }
        ]
    }
    assert client.post("/api/saved-plans", json=dict(SAMPLE_PLAN, itinerary=evil)).status_code == 422

    saved = client.post("/api/saved-plans", json=SAMPLE_PLAN).json()
    assert client.put(f"/api/saved-plans/{saved['id']}", json={"itinerary": evil}).status_code == 422

    fine = {"days": [{"date": "2026-10-01", "weekday": 3, "items": [item("x", map_url="https://maps.google.com/?q=1,2")]}]}
    assert client.put(f"/api/saved-plans/{saved['id']}", json={"itinerary": fine}).status_code == 200


def test_memory_on_a_legacy_bad_date_plan_does_not_crash(client):
    """Plans saved before date validation existed can hold a malformed date;
    "Add memory" on one used to 500."""
    from app.orm import SavedPlan

    user = signup(client)
    db = client.db_session_factory()
    try:
        legacy = SavedPlan(
            user_id=user["id"], email=user["email"], city="pondicherry",
            arrival_date="garbage", departure_date="garbage",
            itinerary_json={"days": []}, plan_request_json={},
        )
        db.add(legacy)
        db.commit()
        plan_id = legacy.id
    finally:
        db.close()

    res = client.post("/api/memories", json={"saved_plan_id": plan_id})
    assert res.status_code == 400  # "wait until your trip starts", not a crash
