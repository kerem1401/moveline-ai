from moveline import db

URL = "/api/escalations"
VALID = {
    "booking_id": "ML-1003",
    "reason": "urgent_departure",
    "priority": "urgent",
    "summary": "Customer's flight leaves soon and they need an earlier pickup than any available window.",
}


def test_create_escalation_persists_and_logs(client, auth, seeded_db):
    res = client.post(URL, headers=auth, json=VALID)
    assert res.status_code == 201
    data = res.get_json()
    assert data["duplicate"] is False
    assert data["escalation"]["reference"].startswith("ESC-")
    assert data["escalation"]["status"] == "open"
    assert "No staff member has reviewed it yet" in data["note"]

    conn = db.connect(seeded_db)  # fresh connection proves it was committed
    row = conn.execute("""SELECT e.priority, e.reason, e.source FROM escalations e
                          JOIN reservations r ON r.id = e.reservation_id WHERE r.booking_id = 'ML-1003'""").fetchone()
    assert tuple(row) == ("urgent", "urgent_departure", "integration_api")
    log = conn.execute("SELECT action, escalation_id FROM activity_log WHERE action = 'escalation.created'").fetchone()
    assert log is not None and log["escalation_id"] is not None
    conn.close()


def test_lookup_reflects_open_escalation(client, auth):
    assert client.get("/api/reservations/ML-1003", headers=auth).get_json()["reservation"]["has_open_escalation"] is False
    client.post(URL, headers=auth, json=VALID)
    assert client.get("/api/reservations/ML-1003", headers=auth).get_json()["reservation"]["has_open_escalation"] is True


def test_duplicate_open_escalation_returns_existing(client, auth, conn):
    first = client.post(URL, headers=auth, json=VALID).get_json()
    second = client.post(URL, headers=auth, json=VALID)
    assert second.status_code == 200
    assert second.get_json()["duplicate"] is True
    assert second.get_json()["escalation"]["reference"] == first["escalation"]["reference"]
    assert conn.execute("SELECT COUNT(*) FROM escalations").fetchone()[0] == 2  # seed's ML-1007 + one new
    assert conn.execute("SELECT COUNT(*) FROM activity_log WHERE action='escalation.created'").fetchone()[0] == 1


def test_seeded_open_escalation_is_detected_as_duplicate(client, auth):
    res = client.post(URL, headers=auth, json={**VALID, "booking_id": "ML-1007", "reason": "customer_requested_human"})
    assert res.status_code == 200 and res.get_json()["duplicate"] is True


def test_different_reason_or_resolved_allows_new_escalation(client, auth, conn):
    client.post(URL, headers=auth, json=VALID)
    other = client.post(URL, headers=auth, json={**VALID, "reason": "billing_question", "priority": "low"})
    assert other.status_code == 201
    conn.execute("UPDATE escalations SET status = 'resolved' WHERE reason = 'urgent_departure'")
    again = client.post(URL, headers=auth, json=VALID)
    assert again.status_code == 201


def test_default_priority_is_normal(client, auth):
    body = {k: v for k, v in VALID.items() if k != "priority"}
    assert client.post(URL, headers=auth, json=body).get_json()["escalation"]["priority"] == "normal"


def test_invalid_escalations(client, auth, conn):
    cases = [
        ({**VALID, "booking_id": "1003"}, 400, "invalid_booking_id"),
        ({**VALID, "booking_id": "ML-9999"}, 404, "reservation_not_found"),
        ({**VALID, "reason": "angry"}, 400, "invalid_reason"),
        ({**VALID, "priority": "critical"}, 400, "invalid_priority"),
        ({**VALID, "summary": "help"}, 400, "invalid_summary"),
        ({**VALID, "summary": "   "}, 400, "invalid_summary"),
        ({k: v for k, v in VALID.items() if k != "summary"}, 400, "invalid_summary"),
    ]
    for body, status, code in cases:
        res = client.post(URL, headers=auth, json=body)
        assert (res.status_code, res.get_json()["error"]["code"]) == (status, code), body
    assert conn.execute("SELECT COUNT(*) FROM escalations").fetchone()[0] == 1  # only the seeded one
