"""
Database models using SQLAlchemy + GeoAlchemy2
"""

from datetime import datetime
from flask_sqlalchemy import SQLAlchemy
from geoalchemy2 import Geometry
import uuid

db = SQLAlchemy()


def init_db(app):
    db.init_app(app)
    with app.app_context():
        db.create_all()


class User(db.Model):
    __tablename__ = "users"

    id            = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    username      = db.Column(db.String(50), unique=True, nullable=False)
    email         = db.Column(db.String(255), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    full_name     = db.Column(db.String(100))
    phone         = db.Column(db.String(15))
    preferred_lang= db.Column(db.String(10), default="en")
    role          = db.Column(db.String(20), default="contributor")
    is_active     = db.Column(db.Boolean, default=True)
    created_at    = db.Column(db.DateTime, default=datetime.utcnow)
    last_login    = db.Column(db.DateTime)

    score         = db.relationship("ContributorScore", backref="user", uselist=False)
    roads         = db.relationship("Road", backref="contributor", lazy="dynamic")

    def to_dict(self):
        return {
            "id": self.id,
            "username": self.username,
            "email": self.email,
            "full_name": self.full_name,
            "role": self.role,
            "preferred_lang": self.preferred_lang,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class ContributorScore(db.Model):
    __tablename__ = "contributor_scores"

    id                = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id           = db.Column(db.String(36), db.ForeignKey("users.id"), unique=True)
    trust_score       = db.Column(db.Float, default=50.0)
    total_submissions = db.Column(db.Integer, default=0)
    accepted_roads    = db.Column(db.Integer, default=0)
    rejected_roads    = db.Column(db.Integer, default=0)
    total_km_mapped   = db.Column(db.Float, default=0.0)
    badges            = db.Column(db.JSON, default=list)
    last_updated      = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            "trust_score": round(self.trust_score, 2),
            "total_submissions": self.total_submissions,
            "accepted_roads": self.accepted_roads,
            "rejected_roads": self.rejected_roads,
            "total_km_mapped": round(self.total_km_mapped, 3),
            "badges": self.badges or [],
            "acceptance_rate": (
                self.accepted_roads / self.total_submissions
                if self.total_submissions > 0 else 0.0
            ),
        }

    def update_trust(self, accepted: bool, weight: float = 1.0):
        """Weighted Bayesian trust update."""
        if accepted:
            delta = weight * (100 - self.trust_score) * 0.05
            self.trust_score = min(100.0, self.trust_score + delta)
            self.accepted_roads += 1
        else:
            delta = weight * self.trust_score * 0.10
            self.trust_score = max(0.0, self.trust_score - delta)
            self.rejected_roads += 1
        self.total_submissions += 1
        self.last_updated = datetime.utcnow()


class Road(db.Model):
    __tablename__ = "roads"

    id                = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name              = db.Column(db.String(255))
    road_type         = db.Column(db.String(50), default="rural")
    geometry          = db.Column(Geometry("LINESTRING", srid=4326), nullable=False)
    snapped_geometry  = db.Column(Geometry("LINESTRING", srid=4326))
    length_meters     = db.Column(db.Float)
    status            = db.Column(db.String(20), default="pending")
    confidence_score  = db.Column(db.Float, default=0.0)
    ml_score          = db.Column(db.Float)
    contributor_id    = db.Column(db.String(36), db.ForeignKey("users.id"))
    admin_area        = db.Column(db.String(255))
    state             = db.Column(db.String(100))
    metadata_         = db.Column("metadata", db.JSON, default=dict)
    tags              = db.Column(db.JSON, default=dict)
    created_at        = db.Column(db.DateTime, default=datetime.utcnow)
    verified_at       = db.Column(db.DateTime)
    updated_at        = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    validations       = db.relationship("Validation", backref="road", lazy="dynamic")

    def to_dict(self, include_geometry=True):
        d = {
            "id": self.id,
            "name": self.name,
            "road_type": self.road_type,
            "length_meters": self.length_meters,
            "status": self.status,
            "confidence_score": self.confidence_score,
            "admin_area": self.admin_area,
            "state": self.state,
            "tags": self.tags or {},
            "metadata": self.metadata_ or {},
            "contributor_id": self.contributor_id,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "verified_at": self.verified_at.isoformat() if self.verified_at else None,
        }
        if include_geometry and self.geometry:
            from geoalchemy2.shape import to_shape
            from shapely.geometry import mapping
            d["geometry"] = mapping(to_shape(self.geometry))
        return d


class Contribution(db.Model):
    __tablename__ = "contributions"

    id              = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id         = db.Column(db.String(36), db.ForeignKey("users.id"))
    road_id         = db.Column(db.String(36), db.ForeignKey("roads.id"))
    raw_gps_points  = db.Column(db.JSON, nullable=False)
    device_info     = db.Column(db.JSON, default=dict)
    upload_method   = db.Column(db.String(20), default="draw")
    submission_ip   = db.Column(db.String(45))
    offline_created_at = db.Column(db.DateTime)
    synced_at       = db.Column(db.DateTime, default=datetime.utcnow)
    created_at      = db.Column(db.DateTime, default=datetime.utcnow)


class Validation(db.Model):
    __tablename__ = "validations"

    id                      = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    road_id                 = db.Column(db.String(36), db.ForeignKey("roads.id"))
    validator_id            = db.Column(db.String(36), db.ForeignKey("users.id"), nullable=True)
    validation_type         = db.Column(db.String(20), default="ai")
    decision                = db.Column(db.String(20))
    confidence              = db.Column(db.Float)
    snap_to_road_applied    = db.Column(db.Boolean, default=False)
    isolation_forest_score  = db.Column(db.Float)
    rule_violations         = db.Column(db.JSON, default=list)
    feature_vector          = db.Column(db.JSON, default=dict)
    road_length_m           = db.Column(db.Float)
    avg_speed_kmh           = db.Column(db.Float)
    max_speed_kmh           = db.Column(db.Float)
    curvature_index         = db.Column(db.Float)
    point_density           = db.Column(db.Float)
    overlap_with_existing   = db.Column(db.Float)
    notes                   = db.Column(db.Text)
    created_at              = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            "id": self.id,
            "road_id": self.road_id,
            "validation_type": self.validation_type,
            "decision": self.decision,
            "confidence": self.confidence,
            "rule_violations": self.rule_violations or [],
            "features": {
                "road_length_m": self.road_length_m,
                "avg_speed_kmh": self.avg_speed_kmh,
                "max_speed_kmh": self.max_speed_kmh,
                "curvature_index": self.curvature_index,
                "point_density": self.point_density,
                "overlap_with_existing": self.overlap_with_existing,
            },
            "notes": self.notes,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
