"""Dashboard pages. Every value shown comes from the database via queries.py."""

from datetime import date, timedelta

from flask import Blueprint, abort, current_app, g, render_template, request

from moveline.dashboard import charts, queries
from moveline.errors import ServiceError
from moveline.validation import normalize_booking_id

bp = Blueprint("dash", __name__)


def _settings():
    return current_app.config["MOVELINE_SETTINGS"]


def _arg(name: str, allowed: tuple[str, ...], default: str = "") -> str:
    value = request.args.get(name, default)
    return value if value in allowed else default


@bp.get("/")
def overview():
    s = _settings()
    today = s.now().astimezone(s.tz).date()
    capacity = queries.capacity_summary(queries.schedule(g.db, s, today, days=14))
    week = queries.capacity_summary(queries.schedule(g.db, s, today, days=7))
    return render_template(
        "overview.html",
        page="overview",
        metrics=queries.overview_metrics(g.db, s),
        esc_counts=queries.escalation_counts(g.db),
        status_counts=queries.status_counts(g.db),
        elig_counts=queries.eligibility_counts(g.db, s),
        cutoff_hours=s.reschedule_cutoff_hours,
        capacity=capacity,
        week=week["totals"],
        chart=charts.capacity_columns(capacity["days"]),
        attention=queries.list_escalations(g.db, s, status="open", limit=5),
        upcoming=queries.upcoming_pickups(g.db, s),
        activity=queries.list_activity(g.db, s, exclude_seed=True, limit=6),
        last_reschedule_at=queries.latest_activity_at(g.db, "reservation.rescheduled"),
        today_label=f"{today.strftime('%A, %B')} {today.day}",
    )


@bp.get("/reservations")
def reservations():
    s = _settings()
    filters = {
        "q": request.args.get("q", "")[:60],
        "status": _arg("status", queries.RESERVATION_STATUSES),
        "eligibility": _arg("eligibility", ("eligible", "not_eligible")),
        "escalation": _arg("escalation", ("open",)),
        "sort": _arg("sort", ("booking", "pickup"), "booking"),
    }
    selected = None
    if raw := request.args.get("selected"):
        try:
            selected = queries.reservation_detail(g.db, normalize_booking_id(raw), s)
        except ServiceError:
            selected = None
    rows = queries.list_reservations(g.db, s, **filters)
    # Non-default filters, carried into every row link so selecting a
    # reservation never resets the search or filters.
    keep = {k: v for k, v in filters.items() if v and not (k == "sort" and v == "booking")}
    return render_template(
        "reservations.html", page="reservations", rows=rows, filters=filters, keep=keep,
        selected=selected, selected_missing=bool(request.args.get("selected")) and selected is None,
        statuses=queries.RESERVATION_STATUSES, status_counts=queries.status_counts(g.db),
    )


@bp.get("/reservations/<booking_id>")
def reservation_page(booking_id):
    try:
        detail = queries.reservation_detail(g.db, normalize_booking_id(booking_id), _settings())
    except ServiceError:
        detail = None
    if detail is None:
        abort(404)
    return render_template("reservation_page.html", page="reservations", r=detail)


@bp.get("/schedule")
def schedule():
    s = _settings()
    today = s.now().astimezone(s.tz).date()
    try:
        start = date.fromisoformat(request.args.get("start", ""))
    except ValueError:
        start = today
    start = max(min(start, today + timedelta(days=60)), today - timedelta(days=14))
    board = queries.schedule(g.db, s, start, days=14)
    return render_template(
        "schedule.html", page="schedule",
        board=board, capacity=queries.capacity_summary(board),
        today_start=today.isoformat(),
        prev_start=(start - timedelta(days=7)).isoformat(),
        next_start=(start + timedelta(days=7)).isoformat(),
        is_current=start == today,
    )


@bp.get("/escalations")
def escalations():
    status = _arg("status", ("open", "resolved", "all"), "open")
    priority = _arg("priority", ("urgent", "high", "normal", "low"))
    return render_template(
        "escalations.html", page="escalations", status=status, priority=priority,
        counts=queries.escalation_counts(g.db),
        rows=queries.list_escalations(g.db, _settings(), status=status, priority=priority),
    )


@bp.get("/activity")
def activity():
    source = _arg("source", tuple(queries.SOURCES))
    rows = queries.list_activity(g.db, _settings(), source=source)
    return render_template(
        "activity.html", page="activity", source=source, sources=queries.SOURCES,
        source_counts=queries.activity_source_counts(g.db),
        rows=rows,
        groups=[{**grp, "entries": queries.collapse_seed_runs(grp["events"])}
                for grp in queries.group_by_day(rows)],
    )
