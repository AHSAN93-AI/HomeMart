"""Blueprint registration and JSON error handlers."""

from __future__ import annotations

from flask import Flask, jsonify
from flask_wtf.csrf import CSRFError

from backend.routes.auth import auth_bp
from backend.routes.bills import bills_bp
from backend.routes.customers import customers_bp
from backend.routes.documents import documents_bp
from backend.routes.products import products_bp
from backend.routes.security_admin import security_admin_bp
from backend.routes.suppliers_orders import suppliers_orders_bp
from backend.routes.users import users_bp


def register_routes_and_errors(app: Flask) -> None:
    for bp in (
        auth_bp,
        users_bp,
        products_bp,
        bills_bp,
        customers_bp,
        suppliers_orders_bp,
        documents_bp,
        security_admin_bp,
    ):
        app.register_blueprint(bp)

    @app.errorhandler(CSRFError)
    def handle_csrf_error(err: CSRFError):
        return jsonify({"error": err.description or "CSRF token missing or invalid"}), 403

    @app.errorhandler(400)
    def handle_400(_err):
        return jsonify({"error": "Bad request"}), 400

    @app.errorhandler(401)
    def handle_401(_err):
        return jsonify({"error": "Unauthorized"}), 401

    @app.errorhandler(403)
    def handle_403(_err):
        return jsonify({"error": "Forbidden"}), 403

    @app.errorhandler(404)
    def handle_404(_err):
        return jsonify({"error": "Not found"}), 404

    @app.errorhandler(413)
    def handle_413(_err):
        return jsonify({"error": "Uploaded payload exceeds maximum allowed size"}), 400

    @app.errorhandler(423)
    def handle_423(_err):
        return jsonify({"error": "Account is locked"}), 423

    @app.errorhandler(429)
    def handle_429(_err):
        return jsonify({"error": "Too many requests"}), 429

    @app.errorhandler(500)
    def handle_500(_err):
        return jsonify({"error": "Internal server error"}), 500
