"""
Rural Road Mapping Platform - Flask Application Entry Point
==========================================================
"""

import os
from flask import Flask, jsonify
from flask_cors import CORS
from flask_jwt_extended import JWTManager
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from dotenv import load_dotenv

from routes.auth import auth_bp
from routes.roads import roads_bp
from routes.validations import validations_bp
from routes.admin import admin_bp
from routes.leaderboard import leaderboard_bp
from models.database import init_db

load_dotenv()

def create_app():
    app = Flask(__name__)

    # ── Configuration ──────────────────────────────────────────
    app.config.update(
        SECRET_KEY=os.getenv("SECRET_KEY", "dev-secret-change-in-prod"),
        JWT_SECRET_KEY=os.getenv("JWT_SECRET_KEY", "jwt-secret-change-in-prod"),
        JWT_ACCESS_TOKEN_EXPIRES=86400,        # 24 hours
        JWT_REFRESH_TOKEN_EXPIRES=2592000,     # 30 days
        SQLALCHEMY_DATABASE_URI=os.getenv(
            "DATABASE_URL",
            "postgresql://postgres:password@localhost:5432/rural_roads"
        ),
        MAPPLS_API_KEY=os.getenv("MAPPLS_API_KEY", ""),
        MAPPLS_CLIENT_ID=os.getenv("MAPPLS_CLIENT_ID", ""),
        MAPPLS_CLIENT_SECRET=os.getenv("MAPPLS_CLIENT_SECRET", ""),
        MAX_CONTENT_LENGTH=50 * 1024 * 1024,  # 50MB for GPX uploads
    )

    # ── Extensions ─────────────────────────────────────────────
    CORS(app, origins=os.getenv("ALLOWED_ORIGINS", "*").split(","))
    JWTManager(app)

    limiter = Limiter(
        app=app,
        key_func=get_remote_address,
        default_limits=["200 per day", "50 per hour"],
        storage_uri=os.getenv("REDIS_URL", "memory://"),
    )

    # ── Database ───────────────────────────────────────────────
    init_db(app)

    # ── Blueprints ─────────────────────────────────────────────
    app.register_blueprint(auth_bp,        url_prefix="/api/auth")
    app.register_blueprint(roads_bp,       url_prefix="/api")
    app.register_blueprint(validations_bp, url_prefix="/api")
    app.register_blueprint(admin_bp,       url_prefix="/api/admin")
    app.register_blueprint(leaderboard_bp, url_prefix="/api")

    # ── Health check ───────────────────────────────────────────
    @app.route("/health")
    def health():
        return jsonify({"status": "ok", "service": "rural-road-mapper"})

    # ── Error handlers ─────────────────────────────────────────
    @app.errorhandler(404)
    def not_found(e):
        return jsonify({"error": "Resource not found"}), 404

    @app.errorhandler(422)
    def unprocessable(e):
        return jsonify({"error": "Unprocessable entity", "details": str(e)}), 422

    @app.errorhandler(429)
    def rate_limited(e):
        return jsonify({"error": "Rate limit exceeded. Please slow down."}), 429

    @app.errorhandler(500)
    def server_error(e):
        return jsonify({"error": "Internal server error"}), 500

    return app


if __name__ == "__main__":
    app = create_app()
    app.run(
        host="0.0.0.0",
        port=int(os.getenv("PORT", 5000)),
        debug=os.getenv("FLASK_DEBUG", "false").lower() == "true"
    )
