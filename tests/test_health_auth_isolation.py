import pytest

from moveline.api import create_api_app
from moveline.config import load_settings


def test_health_is_public_and_minimal(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.get_json() == {"ok": True, "status": "ok"}


@pytest.mark.parametrize("method,path,body", [
    ("get", "/api/reservations/ML-1001", None),
    ("get", "/api/availability?date=2030-01-01", None),
    ("post", "/api/reservations/ML-1001/reschedule", {"slot_id": 1}),
    ("post", "/api/escalations", {"booking_id": "ML-1001"}),
])
def test_missing_token_is_rejected(client, method, path, body):
    res = getattr(client, method)(path, json=body)
    assert res.status_code == 401
    assert res.get_json()["error"]["code"] == "unauthorized"


def test_wrong_token_is_rejected(client):
    res = client.get("/api/reservations/ML-1001", headers={"X-Moveline-Token": "wrong"})
    assert res.status_code == 401
    assert "ML-1001" not in res.get_data(as_text=True)


def test_app_refuses_to_start_without_strong_token(tmp_path, seeded_db):
    for token in (None, "short"):
        with pytest.raises(RuntimeError):
            create_api_app(load_settings(database_path=seeded_db, api_token=token))


def test_api_exposes_only_api_routes(app):
    rules = [r.rule for r in app.url_map.iter_rules()]
    assert rules, "expected routes"
    assert all(rule.startswith("/api/") for rule in rules), rules


@pytest.mark.parametrize("path", ["/", "/dashboard", "/dashboard/escalations", "/admin", "/static/app.css"])
def test_dashboard_paths_are_not_served_by_api(client, auth, path):
    res = client.get(path, headers=auth)
    assert res.status_code == 404
    assert res.get_json()["error"]["code"] == "not_found"


def test_unknown_method_returns_json(client, auth):
    res = client.delete("/api/reservations/ML-1001", headers=auth)
    assert res.status_code == 405
    assert res.get_json()["ok"] is False


def test_oversized_body_rejected(client, auth):
    res = client.post("/api/escalations", headers=auth, json={"summary": "x" * 20000})
    assert res.status_code == 413
