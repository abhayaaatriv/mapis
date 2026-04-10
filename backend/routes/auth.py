"""
Authentication Routes
POST /api/auth/signup
POST /api/auth/login
POST /api/auth/refresh
GET  /api/auth/me
"""

import bcrypt
from datetime import datetime
from flask import Blueprint, request, jsonify, current_app
from flask_jwt_extended import (
    create_access_token, create_refresh_token,
    jwt_required, get_jwt_identity
)
from models.database import db, User, ContributorScore

auth_bp = Blueprint("auth", __name__)


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def check_password(password: str, hashed: str) -> bool:
    return bcrypt.checkpw(password.encode(), hashed.encode())


@auth_bp.route("/signup", methods=["POST"])
def signup():
    """Register a new contributor."""
    data = request.get_json(force=True)

    required = ["username", "email", "password"]
    missing  = [f for f in required if not data.get(f)]
    if missing:
        return jsonify({"error": f"Missing fields: {', '.join(missing)}"}), 400

    username = data["username"].strip().lower()
    email    = data["email"].strip().lower()

    if len(data["password"]) < 8:
        return jsonify({"error": "Password must be at least 8 characters"}), 400

    # Uniqueness check
    if User.query.filter_by(username=username).first():
        return jsonify({"error": "Username already taken"}), 409
    if User.query.filter_by(email=email).first():
        return jsonify({"error": "Email already registered"}), 409

    user = User(
        username=username,
        email=email,
        password_hash=hash_password(data["password"]),
        full_name=data.get("full_name", ""),
        phone=data.get("phone", ""),
        preferred_lang=data.get("lang", "en"),
    )
    db.session.add(user)
    db.session.flush()  # get the ID

    # Initialize contributor score
    score = ContributorScore(user_id=user.id)
    db.session.add(score)
    db.session.commit()

    access_token  = create_access_token(identity=user.id)
    refresh_token = create_refresh_token(identity=user.id)

    return jsonify({
        "message": "Account created successfully",
        "user": user.to_dict(),
        "access_token": access_token,
        "refresh_token": refresh_token,
    }), 201


@auth_bp.route("/login", methods=["POST"])
def login():
    """Authenticate user and return JWT tokens."""
    data  = request.get_json(force=True)
    login = data.get("username") or data.get("email", "")
    pwd   = data.get("password", "")

    if not login or not pwd:
        return jsonify({"error": "Username/email and password required"}), 400

    # Find by username or email
    user = (
        User.query.filter_by(username=login.strip().lower()).first() or
        User.query.filter_by(email=login.strip().lower()).first()
    )

    if not user or not check_password(pwd, user.password_hash):
        return jsonify({"error": "Invalid credentials"}), 401

    if not user.is_active:
        return jsonify({"error": "Account is deactivated"}), 403

    user.last_login = datetime.utcnow()
    db.session.commit()

    access_token  = create_access_token(identity=user.id)
    refresh_token = create_refresh_token(identity=user.id)

    score_dict = user.score.to_dict() if user.score else {}

    return jsonify({
        "user": user.to_dict(),
        "score": score_dict,
        "access_token": access_token,
        "refresh_token": refresh_token,
    })


@auth_bp.route("/refresh", methods=["POST"])
@jwt_required(refresh=True)
def refresh():
    identity = get_jwt_identity()
    return jsonify({"access_token": create_access_token(identity=identity)})


@auth_bp.route("/me", methods=["GET"])
@jwt_required()
def me():
    user_id = get_jwt_identity()
    user    = User.query.get_or_404(user_id)
    score   = user.score.to_dict() if user.score else {}
    return jsonify({"user": user.to_dict(), "score": score})
