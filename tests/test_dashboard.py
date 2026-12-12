import sqlite3

import pytest

from moveline import db
from moveline.api import create_api_app
from moveline.dashboard import create_dashboard_app, queries
from tests.conftest import FROZEN_NOW, TEST_TOKEN, day

PAGES = ["/", "/reservations", "/reservations?selected=ML-1001", "/reservations/ML-1007",
         "/schedule", "/escalations", "/escalations?status=all", "/activity"]


@pytest.fixture
def dash_app(settings, seeded_db):
    return create_dashboard_app(settings)


@pytest.fixture
def dash(dash_app):
    return dash_app.test_client()


def reschedule_ml1001(client, auth):
    res = client.post("/api/reservations/ML-1001/reschedule", headers=auth, json={"date": day(6), "start_time": "15:00"})
    assert res.status_code == 200
    return res


def escalate_ml1003(client, auth):
    res = client.post("/api/escalations", headers=auth, json={
        "booking_id": "ML-1003", "reason": "urgent_departure", "priority": "urgent",
        "summary": "Flight leaves soon and no earlier window is open."})
    assert res.status_code == 201
    return res


# ------------------------------------------------------------------ routes

@pytest.mark.parametrize("path", PAGES)
def test_pages_render(dash, path):
    res = dash.get(path)
    assert res.status_code == 200
    html = res.get_data(as_text=True)
    assert 'id="live-main"' in html and "dashboard.js" in html


def test_unknown_page_and_booking_return_404(dash):
    assert dash.get("/nope").status_code == 404
    assert dash.get("/reservations/ML-9999").status_code == 404
    assert dash.get("/reservations/not-an-id").status_code == 404


def test_bad_query_params_fall_back_safely(dash):
    assert dash.get("/schedule?start=garbage").status_code == 200
    assert dash.get("/escalations?status=drop&priority=x").status_code == 200
    res = dash.get("/reservations?selected=ML-9999")
    assert res.status_code == 200 and "Reservation not found" in res.get_data(as_text=True)


def test_security_headers(dash):
    res = dash.get("/")
    assert "default-src 'self'" in res.headers["Content-Security-Policy"]
    assert res.headers["X-Content-Type-Options"] == "nosniff"


# ----------------------------------------------------------------- metrics

def test_overview_metrics_from_seed(conn, settings):
    m = queries.overview_metrics(conn, settings)
    # Frozen "now" is today 12:00. Confirmed with pickup still ahead:
    # 1001, 1002 (today 15:00), 1003, 1007, 1008, 1009, 1010.
    assert m == {"total_reservations": 10, "upcoming_confirmed": 7, "open_escalations": 1,
                 "urgent_open_escalations": 0, "reschedules_7d": 0}


def test_metrics_reflect_api_mutations(client, auth, conn, settings, dash):
    reschedule_ml1001(client, auth)
    escalate_ml1003(client, auth)
    m = queries.overview_metrics(conn, settings)
    assert (m["reschedules_7d"], m["open_escalations"], m["urgent_open_escalations"]) == (1, 2, 1)
    html = dash.get("/").get_data(as_text=True)
    assert "metric--alert" in html
    assert "ESC-00002 recorded for ML-1003" in html and "ML-1001 rescheduled" in html


def test_resolved_escalations_leave_open_counts(conn, settings, seeded_db):
    w = db.connect(seeded_db)
    w.execute("UPDATE escalations SET status = 'resolved'")
    w.close()
    assert queries.overview_metrics(conn, settings)["open_escalations"] == 0


# --------------------------------------------------- search and filtering

@pytest.mark.parametrize("kwargs,expected", [
    ({"q": "maya"}, ["ML-1001"]),
    ({"q": "ML1001"}, ["ML-1001"]),
    ({"q": "ml-1001"}, ["ML-1001"]),
    ({"q": "Hana Suzuki"}, ["ML-1007"]),
    ({"q": "zzz"}, []),
    ({"status": "on_hold"}, ["ML-1006"]),
    ({"status": "cancelled"}, ["ML-1005"]),
    ({"escalation": "open"}, ["ML-1007"]),
    ({"eligibility": "not_eligible"}, ["ML-1002", "ML-1004", "ML-1005", "ML-1006"]),
])
def test_reservation_filters(conn, settings, kwargs, expected):
    assert [r["booking_id"] for r in queries.list_reservations(conn, settings, **kwargs)] == expected


def test_eligible_filter_and_sorting(conn, settings):
    eligible = [r["booking_id"] for r in queries.list_reservations(conn, settings, eligibility="eligible")]
    assert eligible == ["ML-1001", "ML-1003", "ML-1007", "ML-1008", "ML-1009", "ML-1010"]
    by_pickup = [r["booking_id"] for r in queries.list_reservations(conn, settings, sort="pickup")]
    assert by_pickup[0] == "ML-1004"  # completed, 3 days ago


def test_reservation_search_page_and_ml1001_first(dash):
    html = dash.get("/reservations?q=ML-1001").get_data(as_text=True)
    assert "ML-1001" in html and "ML-1002" not in html
    default = dash.get("/reservations").get_data(as_text=True)
    assert default.index("ML-1001") < default.index("ML-1002")  # booking ID order: ML-1001 is first


def test_selection_preserves_filters_in_links(dash):
    html = dash.get("/reservations?status=confirmed&selected=ML-1001").get_data(as_text=True)
    assert "status=confirmed" in html and "is-selected" in html


# ---------------------------------------------------------- detail data

def test_reservation_detail_contents(conn, settings):
    d = queries.reservation_detail(conn, "ML-1007", settings)
    assert d["customer_name"] == "Hana Suzuki"
    assert d["open_escalations"] == 1 and d["escalations"][0]["reference"] == "ESC-00001"
    assert d["activity"][0]["title"] == "ML-1007 added" and d["activity"][0]["actor"] == "seed"
    assert queries.reservation_detail(conn, "ML-9999", settings) is None


def test_detail_history_shows_reschedule(client, auth, conn, settings, dash):
    reschedule_ml1001(client, auth)
    d = queries.reservation_detail(conn, "ML-1001", settings)
    assert d["date"] == day(6) and d["window"] == "3:00 PM to 5:00 PM"
    latest = d["activity"][0]
    assert latest["kind"] == "reschedule" and latest["source_label"] == "Integration API"
    assert latest["body"].startswith("Moved from") and "3:00 PM" in latest["body"]
    html = dash.get("/reservations?selected=ML-1001").get_data(as_text=True)
    assert "ML-1001 rescheduled" in html and "Integration API" in html


# ------------------------------------------------------------- capacity

def test_schedule_capacity(conn, settings):
    board = queries.schedule(conn, settings, FROZEN_NOW.date(), days=14)
    assert [w["start"] for w in board["windows"]] == ["08:00", "10:00", "13:00", "15:00"]
    cell = lambda offset, col: board["rows"][offset]["cells"][col]  # noqa: E731
    assert (cell(3, 0)["state"], cell(3, 0)["booked"], cell(3, 0)["remaining"]) == ("full", 2, 0)
    assert cell(3, 0)["bookings"] == ["ML-1008", "ML-1009"]
    assert (cell(5, 1)["booked"], cell(5, 1)["remaining"], cell(5, 1)["state"]) == (1, 2, "available")
    assert cell(6, 2)["booked"] == 0  # ML-1005 is cancelled and frees its spot
    assert cell(8, 1)["state"] == "full"  # capacity-1 window held by ML-1010
    assert cell(1, 0)["state"] == "too_soon" and cell(1, 2)["state"] == "available"
    assert cell(0, 0)["state"] == "past"


def test_schedule_matches_api_availability(client, auth, conn, settings):
    api = client.get(f"/api/availability?date={day(3)}", headers=auth).get_json()["slots"]
    board = queries.schedule(conn, settings, FROZEN_NOW.date(), days=4)["rows"][3]["cells"]
    assert [s["status"] for s in api] == [c["state"] for c in board]
    assert [s["spots_remaining"] for s in api] == [c["remaining"] for c in board]


def test_schedule_page_marks_full_slots(dash):
    html = dash.get("/schedule").get_data(as_text=True)
    assert "slot--full" in html and "slot--too_soon" in html and "ML-1008" in html


# ---------------------------------------------------------- escalations

def test_escalation_page_shows_records_and_urgency(client, auth, dash):
    html = dash.get("/escalations").get_data(as_text=True)
    assert "ESC-00001" in html and "Asked for a person" in html and "Awaiting review" in html
    assert "is-urgent" not in html
    escalate_ml1003(client, auth)
    html = dash.get("/escalations").get_data(as_text=True)
    assert "ESC-00002" in html and "Urgent departure" in html and "is-urgent" in html
    assert html.index("ESC-00002") < html.index("ESC-00001")  # urgent sorts first
    assert "No escalations here" in dash.get("/escalations?status=resolved").get_data(as_text=True)


def test_escalation_copy_never_claims_staff_action(client, auth, dash):
    escalate_ml1003(client, auth)
    for path in ("/", "/escalations", "/activity", "/reservations?selected=ML-1003"):
        html = dash.get(path).get_data(as_text=True).lower()
        for claim in ("notified", "has been reviewed", "staff will call", "agent connected", "bland is online"):
            assert claim not in html, (path, claim)


# ------------------------------------------------------------- activity

def test_activity_sources(client, auth, conn, settings, dash):
    seeded = queries.list_activity(conn, settings, source="seed")
    assert len(seeded) == 10 and all(a["source_label"] == "Demo seed" for a in seeded)
    assert queries.list_activity(conn, settings, source="integration_api") == []
    assert "No changes yet" in dash.get("/").get_data(as_text=True)

    reschedule_ml1001(client, auth)
    escalate_ml1003(client, auth)
    api_rows = queries.list_activity(conn, settings, source="integration_api")
    assert [a["kind"] for a in api_rows] == ["escalation", "reschedule"]
    html = dash.get("/activity?source=integration_api").get_data(as_text=True)
    assert "ML-1001 rescheduled" in html and "ESC-00002 recorded for ML-1003" in html
    assert "added" not in html  # seed rows filtered out


# ------------------------------------------------- secrets and isolation

def test_no_token_in_dashboard_responses(dash, dash_app):
    assert dash_app.config["MOVELINE_SETTINGS"].api_token is None
    for path in PAGES + ["/static/dashboard.js", "/static/dashboard.css", "/nope"]:
        body = dash.get(path).get_data(as_text=True)
        assert TEST_TOKEN not in body, path
        assert "X-Moveline-Token" not in body, path


def test_dashboard_has_no_api_routes(dash_app, dash, auth):
    rules = [r.rule for r in dash_app.url_map.iter_rules()]
    assert not any(rule.startswith("/api") for rule in rules)
    assert dash.get("/api/health").status_code == 404
    assert dash.post("/api/escalations", headers=auth, json={}).status_code in (404, 405)


def test_api_still_has_no_dashboard_routes(settings, seeded_db):
    api = create_api_app(settings)
    rules = [r.rule for r in api.url_map.iter_rules()]
    assert all(rule.startswith("/api/") for rule in rules)
    for path in ("/", "/reservations", "/schedule", "/escalations", "/activity", "/static/dashboard.css"):
        assert api.test_client().get(path).status_code == 404


def test_dashboard_connections_are_read_only(seeded_db):
    conn = db.connect(seeded_db, readonly=True)
    with pytest.raises(sqlite3.OperationalError):
        conn.execute("UPDATE reservations SET status = 'cancelled'")
    conn.close()


def test_dashboard_does_not_write(dash, conn):
    before = conn.execute("SELECT COUNT(*) FROM activity_log").fetchone()[0]
    for path in PAGES:
        dash.get(path)
    assert conn.execute("SELECT COUNT(*) FROM activity_log").fetchone()[0] == before
