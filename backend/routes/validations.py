"""
Validation Routes
POST /api/validate-road
GET  /api/validation-report
"""

from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity

from models.database import db, Road, Validation, User
from services.mappls_service import mappls_service
from services.validation_pipeline import get_pipeline, MCPValidatorAgent

validations_bp = Blueprint("validations", __name__)


@validations_bp.route("/validate-road", methods=["POST"])
@jwt_required()
def validate_road():
    """
    POST /api/validate-road
    Body: { "road_id": "...", "override_decision": "accepted|rejected" (admin only) }
    Re-runs or overrides AI validation on a pending road.
    """
    user_id = get_jwt_identity()
    user    = User.query.get_or_404(user_id)
    data    = request.get_json(force=True) or {}
    road_id = data.get("road_id")

    if not road_id:
        return jsonify({"error": "road_id required"}), 400

    road = Road.query.get_or_404(road_id)

    # Admin override
    override = data.get("override_decision")
    if override and user.role == "admin":
        from datetime import datetime
        road.status = "verified" if override == "accepted" else "rejected"
        if road.status == "verified":
            road.verified_at = datetime.utcnow()

        vrec = Validation(
            road_id=road.id,
            validator_id=user_id,
            validation_type="human",
            decision=override,
            confidence=1.0,
            notes=data.get("notes", "Admin override"),
        )
        db.session.add(vrec)
        db.session.commit()
        return jsonify({"road_id": road_id, "decision": override, "type": "human"})

    # Re-run AI validation
    from models.database import Contribution
    contrib = Contribution.query.filter_by(road_id=road_id).first()
    if not contrib:
        return jsonify({"error": "No contribution data found for this road"}), 404

    trust   = user.score.trust_score if user.score else 50.0
    pipeline = get_pipeline(mappls_service)
    agent    = MCPValidatorAgent(pipeline, mappls_service)
    result   = agent.process_submission(road_id, contrib.raw_gps_points, trust)

    return jsonify({
        "road_id": road_id,
        "validation": result["validation"],
        "quality_report": result["quality_report"],
        "agent_log": result["agent_log"],
    })


@validations_bp.route("/validation-report", methods=["GET"])
@jwt_required()
def validation_report():
    """
    GET /api/validation-report
    Summary stats on validations for the current user (or all, for admin).
    """
    user_id = get_jwt_identity()
    user    = User.query.get_or_404(user_id)

    if user.role == "admin":
        roads = Road.query.all()
    else:
        roads = Road.query.filter_by(contributor_id=user_id).all()

    total     = len(roads)
    verified  = sum(1 for r in roads if r.status == "verified")
    rejected  = sum(1 for r in roads if r.status == "rejected")
    pending   = sum(1 for r in roads if r.status == "pending")
    total_km  = sum((r.length_meters or 0) for r in roads if r.status == "verified") / 1000

    return jsonify({
        "total_submissions": total,
        "verified": verified,
        "rejected": rejected,
        "pending": pending,
        "acceptance_rate": round(verified / total, 3) if total else 0,
        "total_km_verified": round(total_km, 3),
    })
