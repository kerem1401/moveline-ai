"""Start the operations dashboard on 127.0.0.1:5051 (local only, never tunneled).

It shares the SQLite database with the integration API but runs as a separate
process and app. It refuses to bind to anything other than a loopback address
because it has no login of its own.
"""

import logging
import os

from waitress import serve

from moveline.config import load_settings
from moveline.dashboard import create_dashboard_app

LOOPBACK = {"127.0.0.1", "localhost", "::1"}


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    host = os.getenv("MOVELINE_DASHBOARD_HOST", "127.0.0.1")
    port = int(os.getenv("MOVELINE_DASHBOARD_PORT", "5051"))
    if host not in LOOPBACK:
        raise SystemExit("The dashboard has no authentication and must bind to 127.0.0.1.")
    settings = load_settings()
    app = create_dashboard_app(settings)
    logging.getLogger("moveline.dashboard").info("Operations dashboard on http://%s:%s", host, port)
    serve(app, host=host, port=port, threads=4)


if __name__ == "__main__":
    main()
