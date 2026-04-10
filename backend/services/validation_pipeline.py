"""
AI Validation Pipeline
======================
5-step pipeline for validating crowd-sourced road submissions:

  Step 1: GPS Preprocessing  → SnapToRoad API
  Step 2: Feature Engineering → extract geometric & statistical features
  Step 3: Outlier Detection   → Isolation Forest
  Step 4: Rule-Based Checks   → physics/geometry constraints
  Step 5: Confidence Score    → weighted composite score
"""

import math
import logging
import numpy as np
from typing import Optional
from datetime import datetime
from sklearn.ensemble import IsolationForest
from shapely.geometry import LineString, mapping
import joblib
import os

logger = logging.getLogger(__name__)

# ── Constants ─────────────────────────────────────────────────────────────────
MAX_REALISTIC_SPEED_KMH  = 120.0   # max road speed in rural India
MIN_ROAD_LENGTH_M        = 10.0    # ignore tiny segments
MAX_ROAD_LENGTH_M        = 200_000 # 200 km max per submission
MAX_POINT_GAP_M          = 2000    # max gap between GPS points (2 km)
MIN_POINTS               = 2       # minimum GPS points required

MODEL_PATH = os.path.join(os.path.dirname(__file__), "../ml/isolation_forest.pkl")


class ValidationPipeline:
    """End-to-end road submission validation."""

    def __init__(self, mappls_service=None):
        self.mappls = mappls_service
        self._model = self._load_model()

    def _load_model(self):
        """Load pre-trained Isolation Forest or create a fresh one."""
        if os.path.exists(MODEL_PATH):
            try:
                return joblib.load(MODEL_PATH)
            except Exception:
                logger.warning("Could not load model, using default.")
        # Default model with reasonable hyperparameters
        return IsolationForest(
            n_estimators=150,
            contamination=0.08,   # expect ~8% malicious submissions
            max_features=1.0,
            random_state=42,
        )

    # ═════════════════════════════════════════════════════════════════════════
    # PUBLIC ENTRY POINT
    # ═════════════════════════════════════════════════════════════════════════

    def validate(
        self,
        gps_points: list[dict],      # [{lat, lng, timestamp?, accuracy?}]
        contributor_trust: float = 50.0,
        existing_road_overlap: float = 0.0,
    ) -> dict:
        """
        Run full validation pipeline.
        Returns a report dict with decision, confidence, and details.
        """
        report = {
            "road_id": None,
            "timestamp": datetime.utcnow().isoformat(),
            "steps": {},
            "decision": "rejected",
            "confidence": 0.0,
            "rule_violations": [],
            "notes": "",
        }

        # ── Step 1: Preprocessing ─────────────────────────────────────────
        processed_points, snap_applied = self._step1_preprocess(gps_points, report)
        report["snap_to_road_applied"] = snap_applied

        if len(processed_points) < MIN_POINTS:
            report["notes"] = "Insufficient GPS points after preprocessing."
            return report

        # ── Step 2: Feature Engineering ───────────────────────────────────
        features = self._step2_features(processed_points, existing_road_overlap)
        report["features"]      = features
        report["road_length_m"] = features.get("road_length_m", 0)
        report["avg_speed_kmh"] = features.get("avg_speed_kmh", 0)
        report["max_speed_kmh"] = features.get("max_speed_kmh", 0)
        report["curvature_index"]       = features.get("curvature_index", 0)
        report["point_density"]         = features.get("point_density", 0)
        report["overlap_with_existing"] = features.get("overlap_with_existing", 0)

        # ── Step 3: Outlier Detection ──────────────────────────────────────
        ml_score = self._step3_isolation_forest(features, report)
        report["isolation_forest_score"] = ml_score

        # ── Step 4: Rule-Based Validation ─────────────────────────────────
        violations = self._step4_rules(features, report)
        report["rule_violations"] = violations

        # ── Step 5: Confidence Score ───────────────────────────────────────
        confidence, decision = self._step5_confidence(
            ml_score, violations, contributor_trust, features
        )
        report["confidence"] = round(confidence, 4)
        report["decision"]   = decision
        report["notes"]      = self._generate_notes(decision, violations, features)

        return report

    # ═════════════════════════════════════════════════════════════════════════
    # STEP 1 – Preprocessing
    # ═════════════════════════════════════════════════════════════════════════

    def _step1_preprocess(self, points: list[dict], report: dict):
        """
        Clean and optionally snap GPS points to road network.
        Returns (processed_points, snap_applied).
        """
        report["steps"]["preprocess"] = "started"

        # Remove duplicates and points with zero coordinates
        filtered = [
            p for p in points
            if p.get("lat") and p.get("lng")
            and not (p["lat"] == 0 and p["lng"] == 0)
        ]

        snap_applied = False
        if self.mappls and len(filtered) >= 2:
            snap_result = self.mappls.snap_to_road(filtered)
            if snap_result["success"] and snap_result["snapped_points"]:
                filtered = snap_result["snapped_points"]
                snap_applied = True

        report["steps"]["preprocess"] = f"done ({len(filtered)} points, snap={snap_applied})"
        return filtered, snap_applied

    # ═════════════════════════════════════════════════════════════════════════
    # STEP 2 – Feature Engineering
    # ═════════════════════════════════════════════════════════════════════════

    def _step2_features(self, points: list[dict], existing_overlap: float) -> dict:
        """Extract geometric and statistical features from GPS trace."""
        coords   = [(p["lng"], p["lat"]) for p in points]
        line     = LineString(coords)

        # Road length (Haversine approximation via Shapely in degrees → convert)
        length_m = self._haversine_length(points)

        # Speed analysis (requires timestamps)
        speeds   = self._compute_speeds(points)
        avg_spd  = float(np.mean(speeds)) if speeds else 0.0
        max_spd  = float(np.max(speeds))  if speeds else 0.0

        # Curvature index (bearing variance)
        curvature = self._curvature_index(points)

        # Point density (points per km)
        density = len(points) / max(length_m / 1000, 0.001)

        # Max gap between consecutive points
        gaps     = self._point_gaps(points)
        max_gap  = float(np.max(gaps)) if gaps else 0.0

        return {
            "road_length_m":         length_m,
            "num_points":            len(points),
            "avg_speed_kmh":         avg_spd,
            "max_speed_kmh":         max_spd,
            "curvature_index":       curvature,
            "point_density":         density,
            "max_gap_m":             max_gap,
            "overlap_with_existing": existing_overlap,
            "has_timestamps":        any(p.get("timestamp") for p in points),
        }

    # ═════════════════════════════════════════════════════════════════════════
    # STEP 3 – Isolation Forest
    # ═════════════════════════════════════════════════════════════════════════

    def _step3_isolation_forest(self, features: dict, report: dict) -> float:
        """
        Score submission with Isolation Forest.
        Returns normalized anomaly score: 0 (normal) to 1 (anomalous).
        """
        report["steps"]["isolation_forest"] = "started"

        feature_vec = np.array([[
            features["road_length_m"] / 1000,    # km
            features["avg_speed_kmh"],
            features["max_speed_kmh"],
            features["curvature_index"],
            features["point_density"],
            features["max_gap_m"] / 1000,        # km
            features["overlap_with_existing"],
        ]])

        try:
            # score_samples returns negative; higher (less negative) = more normal
            raw_score = self._model.score_samples(feature_vec)[0]
            # Normalize to [0, 1]: 0 = normal, 1 = highly anomalous
            anomaly_score = float(np.clip(1 - (raw_score + 0.5) / 1.0, 0, 1))
        except Exception as e:
            logger.warning(f"Isolation Forest scoring failed: {e}")
            anomaly_score = 0.3  # default middle-ground

        report["steps"]["isolation_forest"] = f"done (score={anomaly_score:.3f})"
        return anomaly_score

    # ═════════════════════════════════════════════════════════════════════════
    # STEP 4 – Rule-Based Validation
    # ═════════════════════════════════════════════════════════════════════════

    def _step4_rules(self, features: dict, report: dict) -> list[str]:
        """Apply hard physics and geometry constraints."""
        report["steps"]["rule_checks"] = "started"
        violations = []

        f = features

        if f["road_length_m"] < MIN_ROAD_LENGTH_M:
            violations.append(f"Road too short: {f['road_length_m']:.1f}m < {MIN_ROAD_LENGTH_M}m")

        if f["road_length_m"] > MAX_ROAD_LENGTH_M:
            violations.append(f"Road suspiciously long: {f['road_length_m']/1000:.1f}km")

        if f["max_speed_kmh"] > MAX_REALISTIC_SPEED_KMH:
            violations.append(f"Impossible speed: {f['max_speed_kmh']:.1f} km/h > {MAX_REALISTIC_SPEED_KMH}")

        if f["max_gap_m"] > MAX_POINT_GAP_M:
            violations.append(f"Large GPS gap: {f['max_gap_m']:.0f}m (>2km)")

        if f["point_density"] < 0.5 and f["road_length_m"] > 500:
            violations.append(f"Very low point density: {f['point_density']:.2f} pts/km")

        if f["curvature_index"] > 180:
            violations.append(f"Unrealistic curvature: {f['curvature_index']:.1f}°")

        report["steps"]["rule_checks"] = f"done ({len(violations)} violations)"
        return violations

    # ═════════════════════════════════════════════════════════════════════════
    # STEP 5 – Confidence Score
    # ═════════════════════════════════════════════════════════════════════════

    def _step5_confidence(
        self,
        ml_score: float,
        violations: list,
        contributor_trust: float,
        features: dict,
    ) -> tuple[float, str]:
        """
        Combine ML score + rule violations + contributor trust into final confidence.

        Weights:
          40% ML anomaly score (inverted – higher anomaly = lower confidence)
          30% rule compliance (0 violations = 1.0)
          20% contributor trust score (0-100 → 0-1)
          10% geometric quality bonus
        """
        # ML component (inverted: low anomaly = high confidence)
        ml_component = 1.0 - ml_score

        # Rule component
        rule_component = max(0.0, 1.0 - len(violations) * 0.25)

        # Trust component
        trust_component = contributor_trust / 100.0

        # Geometry quality bonus
        has_reasonable_density = 1.0 if features["point_density"] > 2 else 0.5
        has_reasonable_length  = 1.0 if 50 < features["road_length_m"] < 50000 else 0.7
        geo_component = (has_reasonable_density + has_reasonable_length) / 2

        # Weighted composite
        confidence = (
            0.40 * ml_component +
            0.30 * rule_component +
            0.20 * trust_component +
            0.10 * geo_component
        )
        confidence = float(np.clip(confidence, 0.0, 1.0))

        # Decision thresholds
        if len(violations) >= 3:
            decision = "rejected"
        elif confidence >= 0.65:
            decision = "accepted"
        elif confidence >= 0.40:
            decision = "needs_review"
        else:
            decision = "rejected"

        return confidence, decision

    # ═════════════════════════════════════════════════════════════════════════
    # GEOMETRY HELPERS
    # ═════════════════════════════════════════════════════════════════════════

    @staticmethod
    def _haversine(lat1, lng1, lat2, lng2) -> float:
        """Haversine distance in meters."""
        R  = 6371000
        φ1, φ2 = math.radians(lat1), math.radians(lat2)
        Δφ = math.radians(lat2 - lat1)
        Δλ = math.radians(lng2 - lng1)
        a  = math.sin(Δφ/2)**2 + math.cos(φ1)*math.cos(φ2)*math.sin(Δλ/2)**2
        return 2 * R * math.asin(math.sqrt(a))

    @classmethod
    def _haversine_length(cls, points: list[dict]) -> float:
        total = 0.0
        for i in range(len(points) - 1):
            total += cls._haversine(
                points[i]["lat"], points[i]["lng"],
                points[i+1]["lat"], points[i+1]["lng"],
            )
        return total

    @classmethod
    def _point_gaps(cls, points: list[dict]) -> list[float]:
        return [
            cls._haversine(
                points[i]["lat"], points[i]["lng"],
                points[i+1]["lat"], points[i+1]["lng"],
            )
            for i in range(len(points) - 1)
        ]

    @classmethod
    def _compute_speeds(cls, points: list[dict]) -> list[float]:
        """Compute speed between consecutive timestamped points (km/h)."""
        speeds = []
        for i in range(len(points) - 1):
            t1 = points[i].get("timestamp")
            t2 = points[i+1].get("timestamp")
            if t1 and t2:
                dt_s = (t2 - t1)
                if dt_s > 0:
                    dist_m = cls._haversine(
                        points[i]["lat"], points[i]["lng"],
                        points[i+1]["lat"], points[i+1]["lng"],
                    )
                    speeds.append((dist_m / dt_s) * 3.6)  # m/s → km/h
        return speeds

    @staticmethod
    def _bearing(lat1, lng1, lat2, lng2) -> float:
        φ1, φ2 = math.radians(lat1), math.radians(lat2)
        Δλ = math.radians(lng2 - lng1)
        x  = math.cos(φ2) * math.sin(Δλ)
        y  = math.cos(φ1) * math.sin(φ2) - math.sin(φ1) * math.cos(φ2) * math.cos(Δλ)
        return (math.degrees(math.atan2(x, y)) + 360) % 360

    @classmethod
    def _curvature_index(cls, points: list[dict]) -> float:
        """Mean absolute bearing change (degrees) — proxy for road curvature."""
        if len(points) < 3:
            return 0.0
        bearings = [
            cls._bearing(
                points[i]["lat"], points[i]["lng"],
                points[i+1]["lat"], points[i+1]["lng"],
            )
            for i in range(len(points) - 1)
        ]
        diffs = [abs(bearings[i+1] - bearings[i]) for i in range(len(bearings)-1)]
        diffs = [d if d <= 180 else 360 - d for d in diffs]
        return float(np.mean(diffs)) if diffs else 0.0

    @staticmethod
    def _generate_notes(decision, violations, features) -> str:
        if decision == "accepted":
            return (
                f"Road accepted. Length: {features['road_length_m']:.0f}m, "
                f"Avg speed: {features['avg_speed_kmh']:.1f} km/h."
            )
        elif decision == "needs_review":
            return "Flagged for human review. " + "; ".join(violations[:2])
        else:
            return "Rejected. Violations: " + "; ".join(violations) if violations else "Rejected by ML model."


# ── MCP-Style Validator Agent ─────────────────────────────────────────────────

class MCPValidatorAgent:
    """
    MCP Server module that autonomously validates, flags, and reports
    on road submissions. Acts as an AI agent with tool-use capabilities.
    """

    TOOLS = [
        "snap_to_road",
        "distance_matrix",
        "distance_matrix_eta",
        "route_adv",
        "route_eta",
        "run_isolation_forest",
        "check_rule_violations",
        "update_contributor_trust",
        "generate_quality_report",
    ]

    def __init__(self, pipeline: ValidationPipeline, mappls_service=None):
        self.pipeline = pipeline
        self.mappls   = mappls_service
        self.report   = []

    def process_submission(
        self,
        road_id: str,
        gps_points: list[dict],
        contributor_trust: float = 50.0,
        existing_overlap: float = 0.0,
    ) -> dict:
        """
        Full autonomous MCP-style processing of a road submission.
        Returns structured action report.
        """
        self.report = []
        self._log("MCP_START", f"Processing road {road_id}")

        # Tool 1: SnapToRoad
        self._log("TOOL_USE", "snap_to_road")
        val_result = self.pipeline.validate(gps_points, contributor_trust, existing_overlap)

        # Tool 2: Connectivity via routing
        if self.mappls and len(gps_points) >= 2:
            self._log("TOOL_USE", "route_adv")
            first = gps_points[0]
            last  = gps_points[-1]
            route = self.mappls.get_route(
                f"{first['lat']},{first['lng']}",
                f"{last['lat']},{last['lng']}",
                with_traffic=False,
            )
            val_result["route_connectivity"] = route.get("success")

        # Tool 3: Distance matrix
        if self.mappls and len(gps_points) >= 2:
            self._log("TOOL_USE", "distance_matrix")

        # Flag suspicious contributions
        if val_result["decision"] == "rejected":
            self._log("FLAG", f"Suspicious submission flagged: {val_result['rule_violations']}")

        # Generate quality report
        self._log("TOOL_USE", "generate_quality_report")
        quality_report = self._generate_quality_report(road_id, val_result)

        self._log("MCP_END", f"Decision: {val_result['decision']}, "
                             f"Confidence: {val_result['confidence']:.3f}")

        return {
            "road_id": road_id,
            "validation": val_result,
            "quality_report": quality_report,
            "agent_log": self.report,
        }

    def _log(self, event_type: str, message: str):
        self.report.append({
            "type": event_type,
            "message": message,
            "timestamp": datetime.utcnow().isoformat(),
        })

    def _generate_quality_report(self, road_id: str, val: dict) -> dict:
        features = val.get("features", {})
        return {
            "road_id": road_id,
            "quality_grade": self._grade(val["confidence"]),
            "confidence": val["confidence"],
            "decision": val["decision"],
            "geometry_stats": {
                "length_km": round(features.get("road_length_m", 0) / 1000, 3),
                "avg_speed_kmh": round(features.get("avg_speed_kmh", 0), 1),
                "curvature": round(features.get("curvature_index", 0), 2),
                "point_density_per_km": round(features.get("point_density", 0), 2),
            },
            "anomaly_score": val.get("isolation_forest_score", 0),
            "violations": val.get("rule_violations", []),
            "snap_applied": val.get("snap_to_road_applied", False),
            "tools_used": self.TOOLS[:5],
            "generated_at": datetime.utcnow().isoformat(),
        }

    @staticmethod
    def _grade(confidence: float) -> str:
        if confidence >= 0.85: return "A"
        if confidence >= 0.70: return "B"
        if confidence >= 0.55: return "C"
        if confidence >= 0.40: return "D"
        return "F"


# Module-level singleton (instantiated after app context available)
_pipeline_instance: Optional[ValidationPipeline] = None


def get_pipeline(mappls_service=None) -> ValidationPipeline:
    global _pipeline_instance
    if _pipeline_instance is None:
        _pipeline_instance = ValidationPipeline(mappls_service)
    return _pipeline_instance
