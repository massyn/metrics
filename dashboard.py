"""Show the results of the last metrics.py run in a browser. It never runs a metric.

python dashboard.py             the dashboard
python dashboard.py --admin     and the pages that set up posture's collectors in .env,
                                collecting daily after midnight UTC while it runs
"""

from __future__ import annotations

import argparse
import logging
import os
from pathlib import Path

from dotenv import load_dotenv

# collections read .env afresh each time, so they start from the environment without it
SHELL_ENV = dict(os.environ)
# before web.config reads the environment
load_dotenv(Path(__file__).resolve().parent / ".env")

from web import create_app
from web.config import Config

# what gunicorn serves: never with the admin pages, which only the command line can turn on
app = create_app(Config.from_env())

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the metrics dashboard.")
    parser.add_argument(
        "--admin",
        action="store_true",
        help="add the collector settings pages; serves this machine only",
    )
    if parser.parse_args().admin:
        app = create_app(Config.from_env().with_admin())
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    if app.config["ADMIN"]:
        app.extensions["worker"].start(SHELL_ENV)
    # .env is already loaded, and Flask's own loading would override what is set above
    app.run(
        host=app.config["HOST"],
        port=app.config["PORT"],
        debug=app.config["DEBUG"],
        load_dotenv=False,
    )
