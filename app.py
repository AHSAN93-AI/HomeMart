"""Flask application factory and local development entry point."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from flask import Flask, jsonify, send_from_directory
from werkzeug.middleware.proxy_fix import ProxyFix

from backend.config import BASE_DIR, load_config
from backend.demo_seed import seed_into_app
from backend.extensions import csrf, db
from backend.models import User
from backend.routes import register_routes_and_errors
from backend.security import apply_security_headers, run_security_before_request


def create_app(test_config: dict[str, Any] | None = None) -> Flask:
    """Create and configure the HomeMart Secure Flask backend."""
    static_dir = BASE_DIR / "static"
    app = Flask(
        __name__,
        static_folder=str(static_dir),
        static_url_path="",
    )

    cfg = load_config(test_config)
    app.config.update(cfg)

    if app.config.get("BEHIND_PROXY"):
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)  # type: ignore[method-assign]

    db.init_app(app)

    # Register WAF / IP block / SQLite rate limiting / session check BEFORE CSRFProtect
    # so blocked IPs, malicious payloads, and rate limits trigger before CSRF parsing.
    app.before_request(run_security_before_request)
    csrf.init_app(app)
    app.after_request(apply_security_headers)

    register_routes_and_errors(app)

    @app.get("/")
    def serve_frontend():
        index_path = Path(app.static_folder or "") / "index.html"
        if not index_path.is_file():
            return jsonify({"error": "Frontend index.html not found in static/"}), 404
        return send_from_directory(app.static_folder, "index.html")

    with app.app_context():
        db.create_all()
        if app.config.get("AUTO_SEED_DEMO") and User.query.count() == 0:
            seed_into_app(app, with_demo_data=True, quiet=True)

    return app


if __name__ == "__main__":
    application = create_app()
    application.run(
        host="127.0.0.1",
        port=5000,
        debug=application.config["DEBUG"],
    )
