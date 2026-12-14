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
    assert 'id="live-main"' in html and "moveline.js" in html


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
    for path in PAGES + ["/static/v3/moveline.js", "/static/v3/moveline.css", "/nope"]:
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
    for path in ("/", "/reservations", "/schedule", "/escalations", "/activity", "/static/v3/moveline.css"):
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


# ------------------------------------------------- redesign: derived data

def test_status_and_eligibility_counts(conn, settings):
    assert queries.status_counts(conn) == {"confirmed": 7, "on_hold": 1, "completed": 1, "cancelled": 1}
    # Same rule the API enforces: 1002 is inside the cutoff; 1004-1006 are not confirmed.
    assert queries.eligibility_counts(conn, settings) == {"eligible": 6, "inside_cutoff": 1, "not_confirmed": 3}


def test_capacity_summary_totals(conn, settings):
    board = queries.schedule(conn, settings, FROZEN_NOW.date(), days=14)
    t = queries.capacity_summary(board)["totals"]
    # 14 days x 4 windows x 3 spots, minus the capacity-2 and capacity-1 overrides.
    assert t["capacity"] == 165 and t["windows"] == 56
    # Booked: 1001, 1002, 1003, 1006, 1007, 1008, 1009, 1010 (1005 is cancelled, 1004 is outside the range).
    assert t["booked"] == 8
    # Closed: all of today (12 - ML-1002) and tomorrow's 8 AM and 10 AM windows.
    assert t["closed"] == 17 and t["open"] == 165 - 8 - 17
    assert (t["full_windows"], t["open_windows"]) == (2, 48)
    assert t["pct_booked"] == 5


def test_capacity_summary_agrees_with_board_cells(conn, settings):
    board = queries.schedule(conn, settings, FROZEN_NOW.date(), days=7)
    days = queries.capacity_summary(board)["days"]
    for row, d in zip(board["rows"], days):
        cells = [c for c in row["cells"] if c]
        assert d["booked"] == sum(c["booked"] for c in cells)
        assert d["booked"] + d["open"] + d["closed"] == sum(max(c["capacity"], c["booked"]) for c in cells)


def test_capacity_chart_geometry(conn, settings):
    from moveline.dashboard import charts
    days = queries.capacity_summary(queries.schedule(conn, settings, FROZEN_NOW.date(), days=14))["days"]
    chart = charts.capacity_columns(days)
    assert len(chart["cols"]) == 14
    assert chart["ticks"][0]["value"] == 0 and chart["ticks"][-1]["value"] >= max(d["capacity"] for d in days)
    today = chart["cols"][0]
    assert [s["kind"] for s in today["segments"]] == ["booked", "closed"]  # ML-1002, rest of today closed
    assert all(c["w"] <= 24 for c in chart["cols"])  # bar width cap
    empty = charts.capacity_columns([])
    assert empty["cols"] == []


def test_escalations_carry_booking_context_and_counts(conn, settings, client, auth):
    e = queries.list_escalations(conn, settings)[0]
    assert (e["reference"], e["reservation_status"]) == ("ESC-00001", "confirmed")
    assert e["pickup_window"] == "3:00 PM to 5:00 PM" and e["is_open"]
    c = queries.escalation_counts(conn)
    assert (c["total"], c["open"], c["in_review"], c["resolved"], c["urgent"]) == (1, 1, 0, 0, 0)
    assert c["oldest_open"] == e["created_at"]
    escalate_ml1003(client, auth)
    assert queries.escalation_counts(conn)["urgent"] == 1


def test_escalation_queue_shows_booking_on_file(dash):
    html = dash.get("/escalations").get_data(as_text=True)
    assert "Booking on file" in html and "3:00 PM to 5:00 PM" in html
    assert 'id="esc-n-open" data-live>1<' in html


def test_activity_before_after_and_day_groups(client, auth, conn, settings):
    reschedule_ml1001(client, auth)
    latest = queries.list_activity(conn, settings, source="integration_api")[0]
    assert latest["before"]["window"] == "10:00 AM to 12:00 PM"
    assert latest["after"]["window"] == "3:00 PM to 5:00 PM"
    assert latest["day_label"] == "Today" and latest["time_label"] == "12:00 PM"
    groups = queries.group_by_day(queries.list_activity(conn, settings))
    assert len(groups) == 1 and len(groups[0]["events"]) == 11


def test_activity_page_renders_change_and_historical_wording(client, auth, dash):
    reschedule_ml1001(client, auth)
    escalate_ml1003(client, auth)
    html = dash.get("/activity").get_data(as_text=True)
    assert "change__side--from" in html and "change__side--to" in html
    assert "Recorded for staff review" in html and "Awaiting staff review" not in html


def test_reservation_detail_shows_cutoff_deadline(conn, settings, dash):
    d = queries.reservation_detail(conn, "ML-1001", settings)
    # Pickup is day 5 at 10:00, so the 24-hour cutoff falls on day 4 at 10:00.
    assert d["cutoff_label"].endswith("10:00 AM") and d["cutoff_hours"] == 24
    html = dash.get("/reservations?selected=ML-1001").get_data(as_text=True)
    assert "Can reschedule until" in html and "Automatic changes close in" in html


def test_overview_chart_has_table_view_and_tooltip_data(dash):
    html = dash.get("/").get_data(as_text=True)
    assert html.count('class="chart__col') == 14 and "data-tip-rows=" in html
    assert "View as table" in html and "Reservations by status" in html


@pytest.mark.parametrize("path", PAGES + ["/nope"])
def test_pages_are_csp_compatible(dash, path):
    """The CSP blocks inline styles and scripts; no page may depend on them."""
    import re
    html = dash.get(path).get_data(as_text=True)
    assert ' style="' not in html and " style='" not in html
    assert not re.search(r"<script(?![^>]*\bsrc=)", html)
    assert " on" + "click=" not in html


# ------------------------------------------------------------------ v3

def test_assets_load_from_versioned_folder(dash):
    from moveline.dashboard import ASSET_VERSION
    html = dash.get("/").get_data(as_text=True)
    assert f"/static/{ASSET_VERSION}/moveline.css" in html and f"/static/{ASSET_VERSION}/moveline.js" in html
    assert f"/static/{ASSET_VERSION}/favicon.svg" in html
    for name in ("moveline.css", "moveline.js", "favicon.svg"):
        assert dash.get(f"/static/{ASSET_VERSION}/{name}").status_code == 200


def test_escalation_queue_separates_summary_from_booking_on_file(client, auth, dash):
    escalate_ml1003(client, auth)
    html = dash.get("/escalations").get_data(as_text=True)
    # The model's words are shown verbatim and labeled; the record is labeled separately.
    assert "AI-generated summary" in html and "Flight leaves soon and no earlier window is open." in html
    assert "Booking on file" in html and "Rescheduling" in html
    assert 'class="claim' in html and 'class="record"' in html
    # The seed escalation is not presented as model output.
    assert "Summary from demo seed" in html


def test_escalation_booking_on_file_uses_shared_eligibility_rule(conn, settings):
    from moveline.reservations import reschedule_eligibility
    for e in queries.list_escalations(conn, settings, status="all"):
        row = conn.execute(
            "SELECT r.status, s.slot_date, s.start_time FROM reservations r "
            "JOIN pickup_slots s ON s.id = r.pickup_slot_id WHERE r.booking_id = ?", (e["booking_id"],)).fetchone()
        assert e["eligibility"] == reschedule_eligibility(row, settings.now(), settings)


def test_reservation_rows_show_top_open_priority(client, auth, dash):
    escalate_ml1003(client, auth)
    html = dash.get("/reservations").get_data(as_text=True)
    assert "esc-chip--urgent" in html


def test_nav_count_marks_urgent(client, auth, dash):
    assert "nav__count--urgent" not in dash.get("/").get_data(as_text=True)
    escalate_ml1003(client, auth)
    assert "nav__count--urgent" in dash.get("/").get_data(as_text=True)


def test_collapse_seed_runs_keeps_every_event():
    seed = [{"kind": "seed", "id": i, "time_label": "9:00 AM", "occurred_at": f"t{i}"} for i in (5, 4, 3)]
    api = {"kind": "reschedule", "id": 6, "time_label": "9:05 AM", "occurred_at": "t6"}
    out = queries.collapse_seed_runs([api] + seed)
    assert out[0] is api and out[1]["kind"] == "seed_group" and out[1]["events"] == seed
    # Short runs stay as individual rows.
    assert queries.collapse_seed_runs(seed[:2]) == seed[:2]


def test_activity_groups_seed_rows_but_lists_all_ids(dash):
    html = dash.get("/activity").get_data(as_text=True)
    assert "demo reservations created" in html
    for n in range(1001, 1011):
        assert f"ML-{n}" in html


@pytest.mark.parametrize("seconds,label", [
    (59, "in 1 min"), (3600, "in 1 hour"), (5 * 3600, "in 5 hours"),
    (3 * 86400, "in 3 days"), (-7200, "2 hours ago")])
def test_relative_labels(seconds, label):
    from datetime import timedelta
    assert queries._relative(timedelta(seconds=seconds)) == label


def test_schedule_back_to_today_only_when_offset(dash):
    assert "Back to today" not in dash.get("/schedule").get_data(as_text=True)
    assert "Back to today" in dash.get(f"/schedule?start={day(7)}").get_data(as_text=True)


def test_demo_status_is_read_only_and_uses_shared_rule(settings, seeded_db, conn):
    import manage
    before = conn.execute("SELECT COUNT(*) FROM activity_log").fetchone()[0]
    lines = []
    assert manage.demo_status(settings, out=lines.append) == 0
    text = "\n".join(lines)
    assert "ML-1001" in text and "ML-1010" in text and "yes, until" in text
    assert "ESC-00001 (normal)" in text  # the seeded open escalation on ML-1007
    local = FROZEN_NOW.astimezone(settings.tz).strftime("%I:%M %p")
    assert lines[0].startswith("Now: ") and local in lines[0]  # business time, not UTC
    assert conn.execute("SELECT COUNT(*) FROM activity_log").fetchone()[0] == before
