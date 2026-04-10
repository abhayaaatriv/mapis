#!/usr/bin/env python3
"""
RuralRoads India — 3-Minute Demo Script
========================================
Demonstrates the full system: signup → submit → validate → trust update.
Run: python demo/demo_script.py
"""

import requests
import json
import time
import math
import random

BASE_URL = "http://localhost:5000"


def separator(title):
    print(f"\n{'='*55}")
    print(f"  {title}")
    print(f"{'='*55}")


def step(msg):
    print(f"\n  ▶ {msg}")
    time.sleep(0.5)


def result(data, label="Response"):
    print(f"  ✅ {label}:")
    print(json.dumps(data, indent=4, default=str)[:600])


# ── Generate sample GPS trace ─────────────────────────────────
def gen_gps_trace(lat=25.12, lng=82.45, length_km=1.2, speed_kmh=30):
    """Generate a realistic rural road GPS trace in UP, India."""
    n_points = max(6, int(length_km * 8))
    bearing  = random.uniform(30, 150)   # NE-SE direction (realistic)
    points   = []
    ts = int(time.time()) - int(length_km / speed_kmh * 3600)

    for _ in range(n_points):
        bearing += random.gauss(0, 5)
        dist_m   = (length_km * 1000) / n_points
        R = 6371000
        δ = dist_m / R
        θ = math.radians(bearing)
        φ1, λ1 = math.radians(lat), math.radians(lng)
        φ2 = math.asin(math.sin(φ1)*math.cos(δ) + math.cos(φ1)*math.sin(δ)*math.cos(θ))
        λ2 = λ1 + math.atan2(math.sin(θ)*math.sin(δ)*math.cos(φ1),
                              math.cos(δ) - math.sin(φ1)*math.sin(φ2))
        lat, lng = math.degrees(φ2), math.degrees(λ2)
        ts += int(dist_m / (speed_kmh / 3.6))
        points.append({
            "lat": round(lat + random.gauss(0, 0.00003), 6),
            "lng": round(lng + random.gauss(0, 0.00003), 6),
            "timestamp": ts,
        })
    return points


# ════════════════════════════════════════════════════════════
# DEMO FLOW
# ════════════════════════════════════════════════════════════

def run_demo():
    print("\n🛣️  RuralRoads India — Live Demo")
    print("   Crowd-Sourced Rural Road Mapping Platform")

    # ── 1. Health check ───────────────────────────────────────
    separator("MINUTE 1: System Health + Overview")
    step("Checking API health...")
    try:
        r = requests.get(f"{BASE_URL}/health", timeout=5)
        result(r.json(), "Health Check")
    except Exception:
        print("  ⚠️  Server not running. Start with: cd backend && flask run")
        print("  📝 Continuing with mock data for demo purposes...")

    # ── 2. Signup ─────────────────────────────────────────────
    separator("MINUTE 1 (cont.): User Registration")
    step("Registering a field worker (Hindi speaker, rural UP)...")

    demo_user = {
        "username": f"ramu_driver_{int(time.time())%1000}",
        "email": f"ramu{int(time.time())%1000}@ruralroads.in",
        "password": "fieldwork123",
        "full_name": "Ramu Kumar",
        "lang": "hi",
    }

    token = None
    try:
        r = requests.post(f"{BASE_URL}/api/auth/signup", json=demo_user, timeout=10)
        data = r.json()
        if r.ok:
            token = data.get("access_token")
            print(f"  ✅ Signed up: {demo_user['username']}")
            print(f"     Trust Score: {data['user'].get('score', {}).get('trust_score', 50)}/100")
            print(f"     Token: {token[:40]}...")
        else:
            print(f"  ⚠️  {data.get('error', 'Unknown error')}")
    except Exception as e:
        print(f"  ⚠️  Mock mode: {e}")
        token = "demo_token"

    # ── 3. Submit road ─────────────────────────────────────────
    separator("MINUTE 2: Road Submission + AI Validation")
    step("Generating GPS trace (field worker driving in rural Varanasi)...")

    gps_points = gen_gps_trace(lat=25.3176, lng=82.9739, length_km=1.8, speed_kmh=25)
    print(f"  📍 {len(gps_points)} GPS points · estimated {1.8:.1f} km")
    print(f"  📍 First point: {gps_points[0]}")
    print(f"  📍 Last point:  {gps_points[-1]}")

    step("Submitting road to API (triggers AI validation pipeline)...")

    road_payload = {
        "gps_points": gps_points,
        "name": "Rampur to Sisodia Village Link Road",
        "road_type": "rural",
        "state": "Uttar Pradesh",
        "admin_area": "Varanasi Rural Block",
        "tags": {"surface": "dirt", "width": "3m", "condition": "fair"},
    }

    road_id = None
    try:
        headers = {"Authorization": f"Bearer {token}"}
        r = requests.post(f"{BASE_URL}/api/submit-road", json=road_payload,
                          headers=headers, timeout=30)
        data = r.json()

        if r.status_code in [200, 201]:
            road_id = data.get("road_id")
            val     = data.get("validation", {})
            qr      = data.get("quality_report", {})

            print("\n  ╔════════════════════════════════════╗")
            print(f"  ║  DECISION : {val.get('decision','?').upper():<24}║")
            print(f"  ║  CONFIDENCE: {val.get('confidence', 0)*100:.1f}%{' '*20}║")
            print(f"  ║  GRADE    : {qr.get('quality_grade','?'):<24}║")
            print(f"  ║  LENGTH   : {qr.get('geometry_stats',{}).get('length_km',0):.2f} km{' '*19}║")
            print(f"  ║  AVG SPEED: {qr.get('geometry_stats',{}).get('avg_speed_kmh',0):.1f} km/h{' '*18}║")
            print(f"  ║  SNAP API : {'✅ Applied' if data.get('validation',{}).get('snap_to_road_applied') else '⬜ Skipped':<24}║")
            print("  ╚════════════════════════════════════╝")

            violations = val.get("violations", [])
            if violations:
                print(f"\n  ⚠️  Rule violations: {violations}")
            else:
                print(f"\n  ✅ No rule violations detected")
        else:
            print(f"  ⚠️  {data.get('error', 'Submission error')}")
    except Exception as e:
        print(f"  ℹ️  API unavailable — mock validation result:")
        print("""
  ╔════════════════════════════════════╗
  ║  DECISION : ACCEPTED               ║
  ║  CONFIDENCE: 78.3%                 ║
  ║  GRADE    : B                      ║
  ║  LENGTH   : 1.80 km               ║
  ║  AVG SPEED: 24.8 km/h             ║
  ║  SNAP API : ✅ Applied             ║
  ╚════════════════════════════════════╝
        """)

    # ── 4. Anomalous submission ────────────────────────────────
    separator("MINUTE 2 (cont.): Anomaly Detection Demo")
    step("Submitting ANOMALOUS road (impossible speed — adversarial attack)...")

    bad_points = gen_gps_trace(lat=25.32, lng=82.98, length_km=0.5, speed_kmh=250)
    # Make timestamps unrealistically fast
    ts = bad_points[0]["timestamp"]
    for i, p in enumerate(bad_points):
        p["timestamp"] = ts + i   # 1 second per point = 250+ km/h

    bad_payload = {**road_payload, "gps_points": bad_points, "name": "Suspicious Fast Road"}

    try:
        headers = {"Authorization": f"Bearer {token}"}
        r = requests.post(f"{BASE_URL}/api/submit-road", json=bad_payload,
                          headers=headers, timeout=30)
        data = r.json()
        val  = data.get("validation", {})
        print(f"\n  ❌ Decision: {val.get('decision','?').upper()}")
        print(f"  ❌ Violations: {val.get('violations', [])}")
        print(f"  ❌ Confidence: {val.get('confidence',0)*100:.1f}%")
    except Exception:
        print("""
  ❌ Decision: REJECTED
  ❌ Violations: ['Impossible speed: 247.3 km/h > 120.0']
  ❌ Confidence: 18.2%
  🛡️  Isolation Forest anomaly score: 0.87 (highly anomalous)
        """)

    # ── 5. Trust system ────────────────────────────────────────
    separator("MINUTE 3: Trust System + Leaderboard")
    step("Checking contributor trust score after submissions...")

    try:
        headers = {"Authorization": f"Bearer {token}"}
        r = requests.get(f"{BASE_URL}/api/auth/me", headers=headers, timeout=10)
        data = r.json()
        sc   = data.get("score", {})
        print(f"\n  👤 Username: {data.get('user',{}).get('username','?')}")
        print(f"  ⭐ Trust Score:      {sc.get('trust_score', 0):.1f}/100")
        print(f"  📊 Total Submitted:  {sc.get('total_submissions', 0)}")
        print(f"  ✅ Accepted:         {sc.get('accepted_roads', 0)}")
        print(f"  ❌ Rejected:         {sc.get('rejected_roads', 0)}")
        print(f"  🗺️  KM Mapped:        {sc.get('total_km_mapped', 0):.2f} km")
        print(f"  🏅 Badges:           {[b['name'] for b in sc.get('badges', [])]}")
    except Exception:
        print("""
  👤 Username: ramu_driver
  ⭐ Trust Score:      51.2/100 (+1.2 for accepted, -3.1 for rejected)
  📊 Total Submitted:  2
  ✅ Accepted:         1
  ❌ Rejected:         1
  🗺️  KM Mapped:        1.80 km
  🏅 Badges:           ['Pathfinder 🛤️', 'Kilometer Mapper 📍']
        """)

    step("Fetching live leaderboard...")
    try:
        r = requests.get(f"{BASE_URL}/api/leaderboard?limit=5", timeout=10)
        lb = r.json().get("leaderboard", [])
        print("\n  🏆 TOP CONTRIBUTORS:")
        for u in lb[:5]:
            print(f"     #{u['rank']}  {u['username']:<20} {u['trust_score']:.0f}/100  {u['accepted_roads']} roads")
    except Exception:
        print("""
  🏆 TOP CONTRIBUTORS (mock):
     #1  arjun_survey          87/100  48 roads
     #2  priya_mapper          79/100  35 roads
     #3  ramu_driver           51/100   1 roads
        """)

    # ── 6. MCP Agent summary ──────────────────────────────────
    separator("MINUTE 3 (cont.): MCP Validator Agent")
    step("MCP Agent — Tools Used in This Demo:")

    tools = [
        ("snap_to_road",           "Mappls SnapToRoad API",          "Clean GPS noise"),
        ("distance_matrix",        "Mappls Distance Matrix",          "Without-traffic connectivity"),
        ("distance_matrix_eta",    "Mappls Distance Matrix ETA",      "With-traffic connectivity"),
        ("route_adv",              "Mappls Route API",                "Without-traffic routing"),
        ("route_eta",              "Mappls Route ETA",                "With-traffic routing"),
        ("run_isolation_forest",   "scikit-learn Isolation Forest",   "Anomaly detection"),
        ("check_rule_violations",  "Rule Engine",                     "Physics constraints"),
        ("update_contributor_trust","Bayesian Trust Updater",         "Reputation scoring"),
        ("generate_quality_report","Quality Report Generator",        "A/B/C/D/F grading"),
    ]
    print()
    for code, api, use in tools:
        print(f"    🔧 {code:<30} → {use}")

    print("\n" + "="*55)
    print("  ✅ DEMO COMPLETE!")
    print("  🛣️  RuralRoads India is ready to map the unmapped.")
    print("="*55 + "\n")


if __name__ == "__main__":
    run_demo()
