"""
ML Pipeline: Isolation Forest Training + Sample Data Generator
==============================================================
Run:  python ml/train_model.py
"""

import os
import math
import random
import json
import numpy as np
import joblib
from sklearn.ensemble import IsolationForest
from datetime import datetime, timedelta

MODEL_PATH = os.path.join(os.path.dirname(__file__), "isolation_forest.pkl")
DATA_PATH  = os.path.join(os.path.dirname(__file__), "sample_roads.geojson")

# ─── Feature columns ─────────────────────────────────────────────────────────
FEATURES = [
    "road_length_km",
    "avg_speed_kmh",
    "max_speed_kmh",
    "curvature_index",
    "point_density",
    "max_gap_km",
    "overlap_with_existing",
]

# ─── Haversine helper ─────────────────────────────────────────────────────────
def haversine(lat1, lng1, lat2, lng2):
    R  = 6371000
    φ1, φ2 = math.radians(lat1), math.radians(lat2)
    Δφ, Δλ = math.radians(lat2-lat1), math.radians(lng2-lng1)
    a = math.sin(Δφ/2)**2 + math.cos(φ1)*math.cos(φ2)*math.sin(Δλ/2)**2
    return 2 * R * math.asin(math.sqrt(a))


# ─── Sample GPS trace generators ─────────────────────────────────────────────

def gen_normal_road(
    lat_center=20.5,
    lng_center=78.9,
    length_km=None,
    speed_kmh=None,
):
    """Generate a realistic rural road GPS trace."""
    length_km = length_km or random.uniform(0.1, 15)
    speed_kmh = speed_kmh or random.uniform(15, 60)

    n_points = max(5, int(length_km * random.uniform(4, 12)))
    bearing  = random.uniform(0, 360)

    points = []
    lat, lng = lat_center, lng_center
    ts = int(datetime.now().timestamp()) - int(length_km / speed_kmh * 3600)

    for i in range(n_points):
        # Add slight bearing wobble (realistic road curvature)
        bearing += random.gauss(0, 8)
        dist_m   = (length_km * 1000) / n_points
        lat, lng = _move(lat, lng, bearing, dist_m)
        ts      += int(dist_m / (speed_kmh / 3.6))
        points.append({
            "lat": lat + random.gauss(0, 0.00005),   # realistic GPS noise
            "lng": lng + random.gauss(0, 0.00005),
            "timestamp": ts,
        })
    return points


def gen_anomalous_road(anomaly_type="speed"):
    """Generate an anomalous road submission."""
    base = gen_normal_road()
    if anomaly_type == "speed":
        # Set unrealistically fast timestamps (200+ km/h)
        ts = base[0]["timestamp"]
        for p in base:
            p["timestamp"] = ts
            ts += 1   # 1 second between all points = insane speed
    elif anomaly_type == "teleport":
        # Random teleport mid-trace
        mid = len(base) // 2
        base[mid]["lat"] += 2.0   # 2 degrees away = ~220 km teleport
        base[mid]["lng"] += 2.0
    elif anomaly_type == "tiny":
        # Microscopic road (noise)
        base = base[:2]
        base[1]["lat"] = base[0]["lat"] + 0.00001
        base[1]["lng"] = base[0]["lng"] + 0.00001
    return base


def _move(lat, lng, bearing_deg, distance_m):
    """Move a point by distance_m in bearing direction."""
    R   = 6371000
    δ   = distance_m / R
    θ   = math.radians(bearing_deg)
    φ1  = math.radians(lat)
    λ1  = math.radians(lng)
    φ2  = math.asin(math.sin(φ1)*math.cos(δ) + math.cos(φ1)*math.sin(δ)*math.cos(θ))
    λ2  = λ1 + math.atan2(math.sin(θ)*math.sin(δ)*math.cos(φ1),
                           math.cos(δ) - math.sin(φ1)*math.sin(φ2))
    return math.degrees(φ2), math.degrees(λ2)


# ─── Feature extraction (mirrors pipeline logic) ─────────────────────────────

def extract_features(points):
    from sys import path
    path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

    if len(points) < 2:
        return None

    # Length
    length_m = sum(
        haversine(points[i]["lat"], points[i]["lng"],
                  points[i+1]["lat"], points[i+1]["lng"])
        for i in range(len(points)-1)
    )

    # Speeds
    speeds = []
    for i in range(len(points)-1):
        t1, t2 = points[i].get("timestamp"), points[i+1].get("timestamp")
        if t1 and t2 and t2 > t1:
            d = haversine(points[i]["lat"], points[i]["lng"],
                          points[i+1]["lat"], points[i+1]["lng"])
            speeds.append((d / (t2-t1)) * 3.6)

    avg_spd = float(np.mean(speeds)) if speeds else 30.0
    max_spd = float(np.max(speeds))  if speeds else 30.0

    # Point gaps
    gaps    = [haversine(points[i]["lat"], points[i]["lng"],
                         points[i+1]["lat"], points[i+1]["lng"])
               for i in range(len(points)-1)]
    max_gap = float(np.max(gaps)) if gaps else 0

    density = len(points) / max(length_m / 1000, 0.001)

    return [
        length_m / 1000,
        avg_spd,
        max_spd,
        random.uniform(2, 20),     # curvature (synthetic)
        density,
        max_gap / 1000,
        random.uniform(0, 0.3),    # overlap with existing
    ]


# ─── Training ─────────────────────────────────────────────────────────────────

def generate_training_data(n_normal=2000, n_anomaly=200):
    print(f"Generating {n_normal} normal + {n_anomaly} anomalous samples...")

    X = []
    
    # Normal roads across India (realistic coordinates)
    india_centers = [
        (28.6, 77.2),   # Delhi NCR
        (19.0, 72.8),   # Mumbai
        (12.9, 77.6),   # Bengaluru
        (22.5, 88.3),   # Kolkata
        (17.4, 78.5),   # Hyderabad
        (23.0, 80.0),   # Central India (rural)
        (25.0, 85.0),   # Bihar (rural)
        (20.0, 83.0),   # Odisha (rural)
    ]

    for _ in range(n_normal):
        center = random.choice(india_centers)
        pts    = gen_normal_road(center[0], center[1])
        feat   = extract_features(pts)
        if feat:
            X.append(feat)

    for anomaly_type in ["speed", "teleport", "tiny"] * (n_anomaly // 3):
        pts  = gen_anomalous_road(anomaly_type)
        feat = extract_features(pts)
        if feat:
            X.append(feat)

    return np.array(X)


def train_and_save():
    X = generate_training_data()
    print(f"Training Isolation Forest on {len(X)} samples...")

    model = IsolationForest(
        n_estimators=200,
        contamination=0.09,
        max_features=1.0,
        max_samples="auto",
        random_state=42,
        n_jobs=-1,
    )
    model.fit(X)

    os.makedirs(os.path.dirname(MODEL_PATH), exist_ok=True)
    joblib.dump(model, MODEL_PATH)
    print(f"✅ Model saved to {MODEL_PATH}")

    # Quick evaluation
    scores = model.score_samples(X)
    preds  = model.predict(X)
    n_outliers = sum(1 for p in preds if p == -1)
    print(f"   Detected {n_outliers}/{len(X)} outliers ({100*n_outliers/len(X):.1f}%)")
    print(f"   Score range: [{scores.min():.3f}, {scores.max():.3f}]")
    return model


# ─── Sample GeoJSON generator ─────────────────────────────────────────────────

def generate_sample_geojson(n=50):
    """Generate sample_roads.geojson for demo/testing."""
    features = []
    statuses = ["verified", "verified", "verified", "pending", "rejected"]

    for i in range(n):
        lat = random.uniform(18, 28)
        lng = random.uniform(74, 88)
        pts = gen_normal_road(lat, lng, length_km=random.uniform(0.3, 5))

        coords = [[p["lng"], p["lat"]] for p in pts]
        status = random.choice(statuses)

        features.append({
            "type": "Feature",
            "properties": {
                "id": f"sample-{i:03d}",
                "name": f"Rural Road {i+1}",
                "status": status,
                "confidence": round(random.uniform(0.55, 0.99), 3) if status == "verified" else round(random.uniform(0.1, 0.55), 3),
                "road_type": random.choice(["rural", "village", "farm", "track"]),
                "length_km": round(sum(
                    haversine(pts[j]["lat"], pts[j]["lng"], pts[j+1]["lat"], pts[j+1]["lng"])
                    for j in range(len(pts)-1)
                ) / 1000, 3),
            },
            "geometry": {"type": "LineString", "coordinates": coords},
        })

    geojson = {"type": "FeatureCollection", "features": features}
    os.makedirs(os.path.dirname(DATA_PATH), exist_ok=True)
    with open(DATA_PATH, "w") as f:
        json.dump(geojson, f, indent=2)
    print(f"✅ Sample data saved to {DATA_PATH}")
    return geojson


if __name__ == "__main__":
    train_and_save()
    generate_sample_geojson(100)
    print("\n🎉 ML pipeline ready!")
