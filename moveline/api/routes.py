"""Thin HTTP layer: parse the request, call a service, shape the JSON reply."""

from flask import Blueprint, current_app, g, jsonify, request

from moveline import escalations, reservations
from moveline.errors import ServiceError

bp = Blueprint("api", __name__, url_prefix="/api")


def _settings():
    return current_app.config["MOVELINE_SETTINGS"]


def _json_body() -> dict:
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise ServiceError("invalid_json", "Request body must be a JSON object.", 400)
    return body


def ok(payload: dict, status: int = 200):
    return jsonify({"ok": True, **payload}), status


@bp.get("/health")
def health():
    try:
        g.db.execute("SELECT 1 FROM reservations LIMIT 1").fetchone()
    except Exception:
        return jsonify({"ok": False, "status": "unavailable"}), 503
    return ok({"status": "ok"})


@bp.get("/reservations/<booking_id>")
def lookup_reservation(booking_id):
    return ok({"reservation": reservations.lookup_reservation(g.db, booking_id, _settings())})


@bp.get("/availability")
def check_availability():
    if "date" not in request.args:
        raise ServiceError("invalid_date", "Query parameter 'date' (YYYY-MM-DD) is required.", 400)
    return ok(reservations.check_availability(g.db, request.args["date"], _settings()))


@bp.post("/reservations/<booking_id>/reschedule")
def reschedule_reservation(booking_id):
    return ok(reservations.reschedule_reservation(g.db, booking_id, _json_body(), _settings()))


@bp.post("/escalations")
def create_escalation():
    payload, created = escalations.create_escalation(g.db, _json_body(), _settings())
    return ok(payload, 201 if created else 200)
