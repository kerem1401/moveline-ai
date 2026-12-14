"""Operations dashboard: a separate Flask app from the integration API.

It runs in its own process on 127.0.0.1:5051 and is never tunneled. It shares
the SQLite database and service layer, opens connections read-only, and never
holds the integration API token.
"""

import dataclasses
import logging
from datetime import datetime

from flask import Flask, g, render_template, request

from moveline import db
from moveline.config import Settings, load_settings
from moveline.dashboard import queries

log = logging.getLogger("moveline.dashboard")

# Static assets live under static/<ASSET_VERSION>/. A running dashboard keeps its
# compiled templates in memory but reads static files from disk on every
# request, so a visual release ships under a new folder: a process still on
# the old templates keeps loading the old assets until it is restarted.
ASSET_VERSION = "v3"


def create_dashboard_app(settings: Settings | None = None) -> Flask:
    settings = settings or load_settings()
    # The dashboard never calls the integration API, so drop the token entirely:
    # it cannot leak into a template, a response or browser JavaScript.
    settings = dataclasses.replace(settings, api_token=None)
    if not settings.database_path.exists():
        raise RuntimeError("Database not found. Run: python manage.py init-db && python manage.py seed")

    app = Flask(__name__, static_url_path="/static")
    app.config.update(MOVELINE_SETTINGS=settings, SEND_FILE_MAX_AGE_DEFAULT=0)

    from moveline.dashboard.routes import bp
    app.register_blueprint(bp)

    @app.before_request
    def open_connection():
        if request.endpoint != "static":
            g.db = db.connect(settings.database_path, readonly=True)

    @app.teardown_request
    def close_connection(_exc):
        conn = g.pop("db", None)
        if conn is not None:
            conn.close()

    @app.after_request
    def security_headers(response):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
            "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.endpoint != "static":
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.context_processor
    def shell_context():
        conn = g.get("db")
        counts = queries.escalation_counts(conn) if conn else {"open": 0, "urgent": 0}
        return {
            "asset_version": ASSET_VERSION,
            "nav_open_escalations": counts["open"],
            "nav_urgent_escalations": counts["urgent"],
            "business_tz": settings.timezone_name,
            "rendered_at": settings.now().astimezone(settings.tz),
        }

    _register_filters(app, settings)

    @app.errorhandler(404)
    def not_found(_exc):
        return render_template("error.html", title="Page not found",
                               message="That page does not exist in the operations dashboard."), 404

    @app.errorhandler(Exception)
    def unexpected(exc):
        from werkzeug.exceptions import HTTPException
        if isinstance(exc, HTTPException):
            return exc
        log.exception("Dashboard error on %s", request.path)
        return render_template("error.html", title="Something went wrong",
                               message="The dashboard could not load this page. Check the terminal "
                                       "running run_dashboard.py for details."), 500

    return app


def _register_filters(app: Flask, settings: Settings) -> None:
    def local(iso: str) -> datetime:
        return queries.to_local(iso, settings)

    @app.template_filter("when")
    def when(iso: str) -> str:
        dt = local(iso)
        return f"{dt.strftime('%b')} {dt.day}, {queries._clock(dt.strftime('%H:%M'))}"

    @app.template_filter("ago")
    def ago(iso: str) -> str:
        seconds = int((settings.now() - datetime.fromisoformat(iso)).total_seconds())
        if seconds < 60:
            return "just now"
        for size, unit in ((86400, "day"), (3600, "hour"), (60, "min")):
            if seconds >= size:
                n = seconds // size
                return f"{n} {unit}{'s' if n != 1 and unit != 'min' else ''} ago"
        return ""

    @app.template_filter("clock")
    def clock(dt: datetime) -> str:
        return queries._clock(dt.strftime("%H:%M"))

    @app.template_filter("humanize")
    def humanize(value: str) -> str:
        return (value or "").replace("_", " ").capitalize()
