"""Leaderboard Routes"""
from flask import Blueprint, request, jsonify
from models.database import db, ContributorScore, User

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
