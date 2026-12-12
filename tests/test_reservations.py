from tests.conftest import day, slot_id


def test_lookup_returns_minimum_safe_fields(client, auth):
    res = client.get("/api/reservations/ML-1001", headers=auth)
    assert res.status_code == 200
    r = res.get_json()["reservation"]
    assert r["booking_id"] == "ML-1001"
    assert r["customer_first_name"] == "Maya"
    assert r["status"] == "confirmed"
    assert r["pickup"]["date"] == day(5) and r["pickup"]["start_time"] == "10:00"
    assert r["reschedule"]["eligible"] is True
    body = res.get_data(as_text=True)
    for private in ("Chen", "example.com", "555-01", "Elm Hall", "internal"):
        assert private not in body


def test_lookup_normalizes_spoken_booking_ids(client, auth):
    for raw in ("ml-1001", "ML1001", "ML 1001"):
        assert client.get(f"/api/reservations/{raw}", headers=auth).status_code == 200


def test_lookup_invalid_and_missing(client, auth):
    bad = client.get("/api/reservations/ML-12", headers=auth)
    assert bad.status_code == 400 and bad.get_json()["error"]["code"] == "invalid_booking_id"
    missing = client.get("/api/reservations/ML-9999", headers=auth)
    assert missing.status_code == 404 and missing.get_json()["error"]["code"] == "reservation_not_found"


def test_lookup_reports_ineligible_reservations(client, auth):
    cases = {
        "ML-1002": "change_window_closed",   # pickup is today
        "ML-1004": "reservation_not_eligible",  # completed
        "ML-1005": "reservation_not_eligible",  # cancelled
        "ML-1006": "reservation_not_eligible",  # on hold
    }
    for booking_id, code in cases.items():
        r = client.get(f"/api/reservations/{booking_id}", headers=auth).get_json()["reservation"]
        assert r["reschedule"]["eligible"] is False
        assert r["reschedule"]["reason_code"] == code, booking_id


def test_availability_lists_open_slots(client, auth):
    res = client.get(f"/api/availability?date={day(5)}", headers=auth)
    assert res.status_code == 200
    data = res.get_json()
    assert data["any_available"] is True
    assert len(data["slots"]) == 4
    ten = next(s for s in data["slots"] if s["start_time"] == "10:00")
    assert ten["status"] == "available" and ten["spots_remaining"] == 2  # ML-1001 holds one of 3


def test_availability_shows_fully_booked_slot(client, auth):
    slots = client.get(f"/api/availability?date={day(3)}", headers=auth).get_json()["slots"]
    eight = next(s for s in slots if s["start_time"] == "08:00")
    assert eight == {**eight, "status": "full", "available": False, "spots_remaining": 0}


def test_availability_marks_slots_inside_cutoff_too_soon(client, auth):
    slots = {s["start_time"]: s["status"] for s in
             client.get(f"/api/availability?date={day(1)}", headers=auth).get_json()["slots"]}
    assert slots == {"08:00": "too_soon", "10:00": "too_soon", "13:00": "available", "15:00": "available"}


def test_availability_today_has_past_slots(client, auth):
    slots = {s["start_time"]: s["status"] for s in
             client.get(f"/api/availability?date={day(0)}", headers=auth).get_json()["slots"]}
    assert slots["08:00"] == "past" and slots["15:00"] == "too_soon"


def test_availability_rejects_bad_and_past_dates(client, auth):
    for bad in ("2026-13-40", "tomorrow", "12/20/2026", ""):
        res = client.get(f"/api/availability?date={bad}", headers=auth)
        assert res.status_code == 400 and res.get_json()["error"]["code"] == "invalid_date", bad
    assert client.get("/api/availability", headers=auth).status_code == 400
    past = client.get(f"/api/availability?date={day(-1)}", headers=auth)
    assert past.status_code == 422 and past.get_json()["error"]["code"] == "date_in_past"
    far = client.get(f"/api/availability?date={day(90)}", headers=auth)
    assert far.status_code == 422 and far.get_json()["error"]["code"] == "date_out_of_range"


def test_date_with_no_slots_returns_empty_list(client, auth):
    data = client.get(f"/api/availability?date={day(40)}", headers=auth).get_json()
    assert data["slots"] == [] and data["any_available"] is False


def test_cancelled_reservations_do_not_consume_capacity(client, auth):
    slots = client.get(f"/api/availability?date={day(6)}", headers=auth).get_json()["slots"]
    one_pm = next(s for s in slots if s["start_time"] == "13:00")  # ML-1005 is cancelled here
    assert one_pm["spots_remaining"] == 3
