"""Integration API app: the only service that will be reachable through ngrok.

It registers ONLY /api/* routes. The operations dashboard is a separate Flask
app (Phase 2) that runs on its own localhost-only port, so tunneling this app
can never expose dashboard pages.
"""

import hmac
import logging

from flask import Flask, g, jsonify, request
from werkzeug.exceptions import HTTPException

from moveline import db
from moveline.config import MIN_TOKEN_LENGTH, Settings, load_settings
from moveline.errors import ServiceError

log = logging.getLogger("moveline.api")

PUBLIC_ENDPOINTS = {"api.health"}


def error_response(code: str, message: str, status: int):
    return jsonify({"ok": False, "error": {"code": code, "message": message}}), status


def create_api_app(settings: Settings | None = None) -> Flask:
    settings = settings or load_settings()
    if not settings.api_token or len(settings.api_token) < MIN_TOKEN_LENGTH:
        raise RuntimeError(
            f"MOVELINE_API_TOKEN must be set to a random value of at least {MIN_TOKEN_LENGTH} characters."
        )
    if not settings.database_path.exists():
        raise RuntimeError("Database not found. Run: python manage.py init-db && python manage.py seed")

    # static_folder=None: Flask would otherwise add a /static route.
    app = Flask(__name__, static_folder=None)
    app.config.update(
        MOVELINE_SETTINGS=settings,
        MAX_CONTENT_LENGTH=16 * 1024,  # tool payloads are tiny; reject anything large
    )
    app.json.sort_keys = False  # keep "ok" first and fields in a readable order

    from moveline.api.routes import bp
    app.register_blueprint(bp)

    @app.before_request
    def open_connection_and_authenticate():
        g.db = db.connect(settings.database_path)
        if request.endpoint in PUBLIC_ENDPOINTS or request.endpoint is None:
            return None  # endpoint None means 404; let the 404 handler answer
        supplied = request.headers.get("X-Moveline-Token", "")
        if not hmac.compare_digest(supplied.encode(), settings.api_token.encode()):
            return error_response("unauthorized", "Missing or invalid X-Moveline-Token header.", 401)
        return None

    @app.teardown_request
    def close_connection(_exc):
        conn = g.pop("db", None)
        if conn is not None:
            conn.close()

    @app.after_request
    def log_request(response):
        # Method, path and status only. Never log headers (the token) or bodies (customer data).
        log.info("%s %s -> %s", request.method, request.path, response.status_code)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.errorhandler(ServiceError)
    def handle_service_error(exc: ServiceError):
        return error_response(exc.code, exc.message, exc.status)

    @app.errorhandler(HTTPException)
    def handle_http_error(exc: HTTPException):
        codes = {404: "not_found", 405: "method_not_allowed", 413: "payload_too_large", 400: "bad_request"}
        return error_response(codes.get(exc.code, "http_error"), exc.description or exc.name, exc.code)

    @app.errorhandler(Exception)
    def handle_unexpected(exc: Exception):
        log.exception("Unhandled error on %s %s", request.method, request.path)
        return error_response("internal_error", "An unexpected error occurred.", 500)

    return app
