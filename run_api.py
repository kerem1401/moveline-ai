"""Start the integration API (the only service intended for the ngrok tunnel).

Runs under waitress, a production WSGI server, so Flask's interactive
debugger can never be exposed. Binds to 127.0.0.1 by default.
"""

import logging

from waitress import serve

from moveline.api import create_api_app
from moveline.config import load_settings


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = load_settings()
    app = create_api_app(settings)
    logging.getLogger("moveline.api").info(
        "Integration API on http://%s:%s (timezone %s)", settings.api_host, settings.api_port, settings.timezone_name
    )
    serve(app, host=settings.api_host, port=settings.api_port, threads=4)


if __name__ == "__main__":
    main()
