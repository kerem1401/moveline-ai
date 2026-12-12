import json
import threading

from moveline import db
from moveline.errors import ServiceError
from moveline.reservations import reschedule_reservation
from tests.conftest import day, slot_id

URL = "/api/reservations/{}/reschedule"


def current_slot(conn, booking_id):
    return conn.execute("SELECT pickup_slot_id FROM reservations WHERE booking_id = ?", (booking_id,)).fetchone()[0]


def test_reschedule_by_date_and_time_persists_and_logs(client, auth, conn):
    target = slot_id(conn, 6, "15:00")
    res = client.post(URL.format("ML-1001"), headers=auth, json={"date": day(6), "start_time": "15:00"})
    assert res.status_code == 200, res.get_json()
    data = res.get_json()
    assert data["changed"] is True
    assert data["previous_pickup"]["date"] == day(5)
    assert data["reservation"]["pickup"]["slot_id"] == target
    # Persisted: a fresh connection sees the new slot.
    assert current_slot(conn, "ML-1001") == target
    entry = conn.execute(
        "SELECT actor, details FROM activity_log WHERE action = 'reservation.rescheduled'"
    ).fetchone()
    assert entry["actor"] == "integration_api"
    assert json.loads(entry["details"])["to_slot_id"] == target


def test_reschedule_by_slot_id_and_single_digit_hour(client, auth, conn):
    target = slot_id(conn, 6, "08:00")
    assert client.post(URL.format("ML-1001"), headers=auth, json={"slot_id": target}).status_code == 200
    assert client.post(URL.format("ML-1003"), headers=auth,
                       json={"date": day(6), "start_time": "8:00"}).status_code == 200
    assert current_slot(conn, "ML-1003") == target


def test_repeated_request_is_idempotent(client, auth, conn):
    body = {"date": day(6), "start_time": "13:00"}
    first = client.post(URL.format("ML-1001"), headers=auth, json=body)
    second = client.post(URL.format("ML-1001"), headers=auth, json=body)
    assert first.get_json()["changed"] is True
    assert second.status_code == 200 and second.get_json()["changed"] is False
    logs = conn.execute("SELECT COUNT(*) FROM activity_log WHERE action = 'reservation.rescheduled'").fetchone()[0]
    assert logs == 1
    booked = conn.execute("SELECT COUNT(*) FROM reservations WHERE pickup_slot_id = ? AND booking_id = 'ML-1001'",
                          (slot_id(conn, 6, "13:00"),)).fetchone()[0]
    assert booked == 1


def test_full_slot_rejected_and_nothing_changes(client, auth, conn):
    before = current_slot(conn, "ML-1001")
    res = client.post(URL.format("ML-1001"), headers=auth, json={"date": day(3), "start_time": "08:00"})
    assert res.status_code == 409 and res.get_json()["error"]["code"] == "slot_full"
    assert current_slot(conn, "ML-1001") == before
    assert conn.execute("SELECT COUNT(*) FROM activity_log WHERE action='reservation.rescheduled'").fetchone()[0] == 0


def test_sequential_overbooking_prevented(client, auth, conn):
    target = slot_id(conn, 9, "08:00")  # capacity 3, empty
    results = [client.post(URL.format(b), headers=auth, json={"slot_id": target}).status_code
               for b in ("ML-1001", "ML-1003", "ML-1007", "ML-1008")]
    assert results == [200, 200, 200, 409]
    booked = conn.execute("SELECT COUNT(*) FROM reservations WHERE pickup_slot_id = ?", (target,)).fetchone()[0]
    assert booked == 3


def test_concurrent_requests_for_last_spot(settings, seeded_db, conn):
    target = slot_id(conn, 10, "08:00")
    conn.execute("UPDATE pickup_slots SET capacity = 1 WHERE id = ?", (target,))
    barrier = threading.Barrier(4)
    outcomes = []

    def attempt(booking_id):
        c = db.connect(seeded_db)  # separate connection, like a separate server thread/process
        try:
            barrier.wait()
            reschedule_reservation(c, booking_id, {"slot_id": target}, settings)
            outcomes.append("ok")
        except ServiceError as exc:
            outcomes.append(exc.code)
        finally:
            c.close()

    threads = [threading.Thread(target=attempt, args=(b,)) for b in ("ML-1001", "ML-1003", "ML-1008", "ML-1009")]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert sorted(outcomes) == ["ok", "slot_full", "slot_full", "slot_full"]
    booked = conn.execute("SELECT COUNT(*) FROM reservations WHERE pickup_slot_id = ?", (target,)).fetchone()[0]
    assert booked == 1


def test_capacity_rechecked_at_update_time(client, auth, conn):
    """Availability said yes, then the slot filled before the reschedule arrived."""
    target = slot_id(conn, 10, "13:00")
    conn.execute("UPDATE pickup_slots SET capacity = 1 WHERE id = ?", (target,))
    avail = client.get(f"/api/availability?date={day(10)}", headers=auth).get_json()
    assert next(s for s in avail["slots"] if s["slot_id"] == target)["available"] is True
    assert client.post(URL.format("ML-1003"), headers=auth, json={"slot_id": target}).status_code == 200
    late = client.post(URL.format("ML-1001"), headers=auth, json={"slot_id": target})
    assert late.status_code == 409 and late.get_json()["error"]["code"] == "slot_full"


def test_past_and_too_soon_targets_rejected(client, auth):
    past = client.post(URL.format("ML-1001"), headers=auth, json={"date": day(-1), "start_time": "10:00"})
    assert past.status_code == 422 and past.get_json()["error"]["code"] == "slot_in_past"
    soon = client.post(URL.format("ML-1001"), headers=auth, json={"date": day(1), "start_time": "08:00"})
    assert soon.status_code == 422 and soon.get_json()["error"]["code"] == "slot_too_soon"


def test_ineligible_reservations_rejected(client, auth):
    body = {"date": day(6), "start_time": "10:00"}
    for booking_id, code in [("ML-1002", "change_window_closed"), ("ML-1004", "reservation_not_eligible"),
                             ("ML-1005", "reservation_not_eligible"), ("ML-1006", "reservation_not_eligible")]:
        res = client.post(URL.format(booking_id), headers=auth, json=body)
        assert res.status_code == 409 and res.get_json()["error"]["code"] == code, booking_id


def test_invalid_reschedule_inputs(client, auth, conn):
    cases = [
        ({}, 400, "invalid_request"),
        ({"date": day(6)}, 400, "invalid_time"),
        ({"date": day(6), "start_time": "25:00"}, 400, "invalid_time"),
        ({"date": day(6), "start_time": "1pm"}, 400, "invalid_time"),
        ({"date": "2026-02-30", "start_time": "10:00"}, 400, "invalid_date"),
        ({"slot_id": "12"}, 400, "invalid_slot_id"),
        ({"slot_id": True}, 400, "invalid_slot_id"),
        ({"slot_id": 999999}, 404, "slot_not_found"),
        ({"date": day(6), "start_time": "11:00"}, 404, "slot_not_found"),
        ({"slot_id": slot_id(conn, 6, "08:00"), "date": day(6), "start_time": "10:00"}, 400, "slot_mismatch"),
    ]
    for body, status, code in cases:
        res = client.post(URL.format("ML-1001"), headers=auth, json=body)
        assert (res.status_code, res.get_json()["error"]["code"]) == (status, code), body
    assert client.post(URL.format("ML-9999"), headers=auth, json={"slot_id": 1}).status_code == 404
    raw = client.post(URL.format("ML-1001"), headers={**auth, "Content-Type": "application/json"}, data="{not json")
    assert raw.status_code == 400 and raw.get_json()["error"]["code"] == "invalid_json"
