"""
Road Contribution Routes
POST /api/submit-road
GET  /api/roads
GET  /api/road/<id>
POST /api/roads/<id>/validate   (trigger AI validation)
"""

import gpxpy
import json
from datetime import datetime
from flask import Blueprint, request, jsonify, current_app
from flask_jwt_extended import jwt_required, get_jwt_identity
from geoalchemy2.shape import from_shape
from shapely.geometry import LineString

from models.database import db, Road, Contribution, User
from services.mappls_service import mappls_service
from services.validation_pipeline import get_pipeline, MCPValidatorAgent

roads_bp = Blueprint("roads", __name__)


def parse_geojson_linestring(geojson: dict) -> list[dict]:
    """Extract [{lat, lng}] from GeoJSON LineString."""
    coords = geojson.get("coordinates", [])
    return [{"lng": c[0], "lat": c[1]} for c in coords]


def points_to_linestring(points: list[dict]):
    """Convert list of {lat, lng} to Shapely LineString."""
    coords = [(p["lng"], p["lat"]) for p in points]
    if len(coords) < 2:
        return None
    return LineString(coords)


@roads_bp.route("/submit-road", methods=["POST"])
@jwt_required()
def submit_road():
    """
    Submit a new road contribution.
    Accepts:
      - GeoJSON LineString in body
      - GPX file upload
      - Raw GPS point array
    Triggers async AI validation.
    """
    user_id = get_jwt_identity()
    user    = User.query.get_or_404(user_id)

    # ── Parse input ────────────────────────────────────────────────────────
    gps_points   = []
    upload_method = "draw"

    if "gpx" in request.files:
        # GPX file upload
        upload_method = "gpx"
        gpx_data = request.files["gpx"].read().decode("utf-8")
        try:
            gpx = gpxpy.parse(gpx_data)
            for track in gpx.tracks:
                for segment in track.segments:
                    for pt in segment.points:
                        gps_points.append({
                            "lat": pt.latitude,
                            "lng": pt.longitude,
                            "timestamp": int(pt.time.timestamp()) if pt.time else None,
                        })
        except Exception as e:
            return jsonify({"error": f"Invalid GPX file: {e}"}), 400

    else:
        data = request.get_json(force=True) or {}

        if "geometry" in data and data["geometry"].get("type") == "LineString":
            gps_points    = parse_geojson_linestring(data["geometry"])
            upload_method = "draw"
        elif "gps_points" in data:
            gps_points    = data["gps_points"]
            upload_method = "manual"
        else:
            return jsonify({"error": "Provide geometry (GeoJSON) or gps_points array"}), 400

    if len(gps_points) < 2:
        return jsonify({"error": "At least 2 GPS points required"}), 400

    # ── Build geometry ─────────────────────────────────────────────────────
    line = points_to_linestring(gps_points)
    if not line:
        return jsonify({"error": "Cannot build road geometry from points"}), 400

    data = request.get_json(force=True) or {}

    # ── Create Road record ─────────────────────────────────────────────────
    road = Road(
        name=data.get("name", f"Road by {user.username}"),
        road_type=data.get("road_type", "rural"),
        geometry=from_shape(line, srid=4326),
        contributor_id=user_id,
        admin_area=data.get("admin_area", ""),
        state=data.get("state", ""),
        tags=data.get("tags", {}),
        metadata_={
            "device_info": data.get("device_info", {}),
            "upload_method": upload_method,
            "submission_time": datetime.utcnow().isoformat(),
        },
        status="pending",
    )
    db.session.add(road)
    db.session.flush()

    # ── Contribution record ────────────────────────────────────────────────
    contrib = Contribution(
        user_id=user_id,
        road_id=road.id,
        raw_gps_points=gps_points,
        upload_method=upload_method,
        device_info=data.get("device_info", {}),
        submission_ip=request.remote_addr,
        offline_created_at=(
            datetime.fromisoformat(data["offline_created_at"])
            if data.get("offline_created_at") else None
        ),
    )
    db.session.add(contrib)
    db.session.commit()

    # ── Trigger AI Validation (synchronous for demo; use Celery in prod) ──
    trust_score = user.score.trust_score if user.score else 50.0
    pipeline    = get_pipeline(mappls_service)
    agent       = MCPValidatorAgent(pipeline, mappls_service)
    mcp_result  = agent.process_submission(road.id, gps_points, trust_score)

    val_result = mcp_result["validation"]
    _apply_validation_result(road, user, val_result)
    db.session.commit()

    return jsonify({
        "message": "Road submitted and validated",
        "road_id": road.id,
        "status": road.status,
        "confidence": road.confidence_score,
        "validation": {
            "decision": val_result["decision"],
            "confidence": val_result["confidence"],
            "violations": val_result.get("rule_violations", []),
            "notes": val_result.get("notes", ""),
        },
        "quality_report": mcp_result["quality_report"],
    }), 201


def _apply_validation_result(road: Road, user: User, val: dict):
    """Apply validation outcome to road and contributor score."""
    from models.database import Validation

    decision   = val["decision"]
    confidence = val["confidence"]

    # Update road
    road.confidence_score = confidence
    road.ml_score         = val.get("isolation_forest_score", 0)
    if decision == "accepted":
        road.status      = "verified"
        road.verified_at = datetime.utcnow()
    elif decision == "rejected":
        road.status = "rejected"
    else:
        road.status = "pending"   # needs_review stays pending

    # Snapped geometry
    snapped = val.get("snapped_points")
    if snapped and len(snapped) >= 2:
        line = points_to_linestring(snapped)
        if line:
            road.snapped_geometry = from_shape(line, srid=4326)

    # Validation record
    f   = val.get("features", {})
    vrec = Validation(
        road_id=road.id,
        validation_type="ai",
        decision=decision,
        confidence=confidence,
        snap_to_road_applied=val.get("snap_to_road_applied", False),
        isolation_forest_score=val.get("isolation_forest_score"),
        rule_violations=val.get("rule_violations", []),
        feature_vector=f,
        road_length_m=f.get("road_length_m"),
        avg_speed_kmh=f.get("avg_speed_kmh"),
        max_speed_kmh=f.get("max_speed_kmh"),
        curvature_index=f.get("curvature_index"),
        point_density=f.get("point_density"),
        overlap_with_existing=f.get("overlap_with_existing"),
        notes=val.get("notes", ""),
    )
    db.session.add(vrec)

    # Update contributor score
    if user.score:
        accepted = decision == "accepted"
        weight   = min(confidence * 2, 1.0)  # high confidence = stronger weight
        user.score.update_trust(accepted, weight)

        if accepted and road.length_meters:
            user.score.total_km_mapped += road.length_meters / 1000

        # Badge check
        _check_badges(user)


def _check_badges(user: User):
    """Award badges based on current score."""
    from models.database import db
    s = user.score
    if not s:
        return

    earned = {b["code"] for b in (s.badges or [])}

    def award(code, name, icon):
        if code not in earned:
            s.badges = (s.badges or []) + [{"code": code, "name": name, "icon": icon, "earned_at": datetime.utcnow().isoformat()}]

    if s.total_submissions >= 1:         award("first_road",    "Pathfinder",       "🛤️")
    if s.accepted_roads >= 10:           award("ten_roads",     "Road Builder",     "🏗️")
    if s.accepted_roads >= 100:          award("hundred_roads", "Highway Hero",     "🦸")
    if s.trust_score >= 90:              award("trust_master",  "Trust Champion",   "⭐")
    if s.total_km_mapped >= 1:           award("first_km",      "Kilometer Mapper", "📍")
    if s.total_km_mapped >= 100:         award("hundred_km",    "Century Mapper",   "🗺️")


@roads_bp.route("/roads", methods=["GET"])
def get_roads():
    """
    GET /api/roads
    Query params: status, bbox (minlng,minlat,maxlng,maxlat), limit, offset
    """
    status = request.args.get("status", "verified")
    limit  = min(int(request.args.get("limit", 100)), 500)
    offset = int(request.args.get("offset", 0))
    bbox   = request.args.get("bbox")   # "minlng,minlat,maxlng,maxlat"

    query = Road.query

    if status != "all":
        query = query.filter_by(status=status)

    if bbox:
        try:
            minlng, minlat, maxlng, maxlat = map(float, bbox.split(","))
            from geoalchemy2.functions import ST_Intersects, ST_MakeEnvelope
            query = query.filter(
                ST_Intersects(
                    Road.geometry,
                    ST_MakeEnvelope(minlng, minlat, maxlng, maxlat, 4326),
                )
            )
        except ValueError:
            pass

    total = query.count()
    roads = query.order_by(Road.created_at.desc()).limit(limit).offset(offset).all()

    return jsonify({
        "total": total,
        "limit": limit,
        "offset": offset,
        "roads": [r.to_dict() for r in roads],
    })


@roads_bp.route("/road/<road_id>", methods=["GET"])
def get_road(road_id):
    """GET /api/road/<id> — detailed road info with validations."""
    road = Road.query.get_or_404(road_id)
    data = road.to_dict()

    # Include validation history
    validations = road.validations.order_by("created_at").all()
    data["validations"] = [v.to_dict() for v in validations]

    # Include contributor info
    if road.contributor:
        data["contributor"] = {
            "username": road.contributor.username,
            "trust_score": road.contributor.score.trust_score if road.contributor.score else 50,
        }

    return jsonify(data)
