"""Admin Routes"""
from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from models.database import db, Road, User, ContributorScore, Validation

admin_bp = Blueprint("admin", __name__)

def require_admin():
    uid  = get_jwt_identity()
    user = User.query.get(uid)
    if not user or user.role != "admin":
        return None, jsonify({"error": "Admin access required"}), 403
    return user, None, None

@admin_bp.route("/submissions", methods=["GET"])
@jwt_required()
def list_submissions():
    user, err, code = require_admin()
    if err: return err, code

    status = request.args.get("status", "pending")
    limit  = min(int(request.args.get("limit", 50)), 200)
    roads  = Road.query.filter_by(status=status).order_by(Road.created_at.desc()).limit(limit).all()
    return jsonify({"roads": [r.to_dict() for r in roads], "count": len(roads)})

@admin_bp.route("/flagged", methods=["GET"])
@jwt_required()
def flagged_roads():
    user, err, code = require_admin()
    if err: return err, code
    roads = Road.query.filter(Road.confidence_score < 0.4, Road.status == "pending").all()
    return jsonify({"roads": [r.to_dict() for r in roads]})

@admin_bp.route("/stats", methods=["GET"])
@jwt_required()
def stats():
    user, err, code = require_admin()
    if err: return err, code
    return jsonify({
        "total_roads": Road.query.count(),
        "verified": Road.query.filter_by(status="verified").count(),
        "pending": Road.query.filter_by(status="pending").count(),
        "rejected": Road.query.filter_by(status="rejected").count(),
        "total_users": User.query.filter_by(role="contributor").count(),
        "total_km": db.session.query(db.func.sum(Road.length_meters)).filter_by(status="verified").scalar() or 0,
    })


"""Leaderboard Routes"""
leaderboard_bp = Blueprint("leaderboard", __name__)

@leaderboard_bp.route("/leaderboard", methods=["GET"])
def leaderboard():
    limit = min(int(request.args.get("limit", 20)), 100)
    scores = (
        ContributorScore.query
        .order_by(ContributorScore.trust_score.desc(), ContributorScore.accepted_roads.desc())
        .limit(limit).all()
    )
    result = []
    for i, s in enumerate(scores):
        user = User.query.get(s.user_id)
        if user:
            result.append({
                "rank": i + 1,
                "username": user.username,
                "full_name": user.full_name,
                **s.to_dict(),
            })
    return jsonify({"leaderboard": result})
