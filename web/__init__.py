"""The dashboard's Flask app."""

from __future__ import annotations

from flask import Flask
from flask_talisman import Talisman
from flask_wtf import CSRFProtect
from jinja2 import select_autoescape

from env_store import EnvStore
from web.charts import gauge_arc, gauge_point
from web.config import Config
from web.scorecard import slug

CDN = "https://cdn.jsdelivr.net"
CSP = {
    "default-src": "'self'",
    "script-src": ["'self'", CDN],
    "style-src": ["'self'", CDN],
    "img-src": ["'self'", "data:"],
    # Bootstrap Icons loads its font from the CDN
    "font-src": ["'self'", CDN],
}


def create_app(config: Config) -> Flask:
    app = Flask(__name__)
    app.config.from_object(config)
    # Flask only escapes .html and friends, so without this the layout wouldn't be escaped
    app.jinja_env.autoescape = select_autoescape(
        ("html", "html.j2"), default_for_string=True
    )
    CSRFProtect(app)
    # served over plain HTTP on the local machine; a proxy adds HTTPS when deployed
    Talisman(
        app,
        content_security_policy=CSP,
        content_security_policy_nonce_in=["script-src"],
        force_https=False,
        strict_transport_security=False,
        session_cookie_secure=False,
    )

    from web.routes import bp

    app.register_blueprint(bp)
    if config.ADMIN:
        from web.admin.health import collected_at, output_folder
        from web.admin.metric_routes import bp as metric_admin_bp
        from web.admin.routes import bp as admin_bp
        from web.admin.sources import has_collectors
        from web.admin.worker import Worker

        # refuses other host names, which stops a web page reaching this app by DNS rebinding
        app.config["TRUSTED_HOSTS"] = ["127.0.0.1", "localhost"]
        store = EnvStore(config.ENV_FILE)
        app.extensions["env_store"] = store
        # dashboard.py starts it; until then runs are only queued
        app.extensions["worker"] = Worker(
            config.ENV_FILE,
            config.RUN_PATH,
            lambda: has_collectors(store),
            lambda: collected_at(output_folder(store.read_all())),
        )
        app.register_blueprint(admin_bp)
        app.register_blueprint(metric_admin_bp)
    app.jinja_env.filters["slug"] = slug
    app.jinja_env.globals.update(gauge_arc=gauge_arc, gauge_point=gauge_point)
    return app
