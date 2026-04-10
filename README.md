# 🛣️ RuralRoads India — Crowd-Sourced Rural Road Mapping Platform

> **PS-08 · Expert Level · Rural & Infrastructure Theme**
> Map the unmapped. Validate the crowd. Connect rural India.

---

## 📋 Table of Contents

1. [Overview](#overview)
2. [Architecture](#architecture)
3. [Tech Stack](#tech-stack)
4. [Project Structure](#project-structure)
5. [Quick Start](#quick-start)
6. [API Reference](#api-reference)
7. [AI Validation Pipeline](#ai-validation-pipeline)
8. [MCP Server Design](#mcp-server-design)
9. [Offline-First Architecture](#offline-first-architecture)
10. [Contributor Trust System](#contributor-trust-system)
11. [Mappls API Integration](#mappls-api-integration)
12. [Deployment](#deployment)
13. [Demo Script](#demo-script)

---

## Overview

Hundreds of thousands of rural roads in India are **unmapped or inaccurately mapped**. This creates life-threatening gaps in emergency response, agri-logistics, and public health delivery.

**RuralRoads India** is a crowd-sourced mapping platform where:
- Field workers, drivers, and citizens contribute road data via GPS traces or drawn routes
- An AI pipeline validates, cleans, and scores each submission
- Verified roads are merged into a live road graph
- Contributors are scored, ranked, and rewarded with badges

---

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│                    FRONTEND (PWA)                         │
│  Mappls Maps SDK · Service Worker · IndexedDB            │
│  Draw roads · Upload GPX · View submissions              │
└────────────────────┬─────────────────────────────────────┘
                     │ REST/JSON (JWT Auth)
┌────────────────────▼─────────────────────────────────────┐
│                 FLASK BACKEND (Python)                    │
│                                                           │
│  /api/auth/*        JWT authentication                   │
│  /api/submit-road   Accept GPS traces + GeoJSON          │
│  /api/roads         Serve verified/pending roads         │
│  /api/validate-road Trigger AI re-validation             │
│  /api/admin/*       Admin dashboard APIs                 │
│  /api/leaderboard   Contributor rankings                 │
└──────┬──────────────────────┬────────────────────────────┘
       │                      │
┌──────▼──────┐    ┌──────────▼──────────────────────────┐
│  PostgreSQL  │    │      AI VALIDATION PIPELINE          │
│  + PostGIS  │    │                                      │
│             │    │  Step 1: SnapToRoad (Mappls API)     │
│  users      │    │  Step 2: Feature Engineering          │
│  roads      │    │  Step 3: Isolation Forest (sklearn)  │
│  validations│    │  Step 4: Rule-Based Checks           │
│  scores     │    │  Step 5: Confidence Score Fusion     │
│  graph_nodes│    └──────────┬───────────────────────────┘
└─────────────┘               │
                    ┌─────────▼────────────────────────────┐
                    │        MCP VALIDATOR AGENT            │
                    │                                      │
                    │  Tools: snap_to_road, route_adv,     │
                    │  route_eta, distance_matrix,          │
                    │  distance_matrix_eta,                 │
                    │  run_isolation_forest,               │
                    │  generate_quality_report             │
                    └──────────────────────────────────────┘
```

---

## Tech Stack

| Layer       | Technology                              |
|-------------|------------------------------------------|
| Frontend    | Vanilla JS PWA + Mappls Maps SDK         |
| Backend     | Python 3.11 + Flask 3.0                  |
| Database    | PostgreSQL 15 + PostGIS 3.4              |
| ML          | scikit-learn (Isolation Forest)          |
| Maps        | Mappls Maps SDK + REST APIs              |
| Auth        | JWT (flask-jwt-extended)                 |
| Offline     | Service Workers + IndexedDB              |
| Deploy      | Docker Compose + Gunicorn + Nginx        |

---

## Project Structure

```
rural-road-mapper/
├── backend/
│   ├── app.py                    ← Flask app factory
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── models/
│   │   └── database.py           ← SQLAlchemy models
│   ├── routes/
│   │   ├── auth.py               ← POST /signup, /login
│   │   ├── roads.py              ← POST /submit-road, GET /roads
│   │   ├── validations.py        ← POST /validate-road
│   │   ├── admin.py              ← Admin dashboard APIs
│   │   └── leaderboard.py        ← GET /leaderboard
│   └── services/
│       ├── mappls_service.py     ← All Mappls API calls
│       └── validation_pipeline.py← AI validation + MCP agent
├── frontend/
│   └── public/
│       ├── index.html            ← Main PWA (mobile-first)
│       ├── manifest.json         ← PWA manifest
│       └── service-worker.js     ← Offline-first SW
├── database/
│   └── schema.sql                ← PostgreSQL + PostGIS schema
├── ml/
│   ├── train_model.py            ← Isolation Forest training
│   └── isolation_forest.pkl      ← Trained model (generated)
├── docker-compose.yml
├── .env.example
└── README.md
```

---

## Quick Start

### Prerequisites

- Python 3.11+
- PostgreSQL 15 + PostGIS extension
- Mappls API Key (get at [apis.mappls.com](https://apis.mappls.com/console/))
- Redis (optional, for rate limiting)

### 1. Clone & Configure

```bash
git clone https://github.com/yourorg/rural-road-mapper.git
cd rural-road-mapper
cp .env.example .env
# Edit .env and fill in your Mappls API key and DB credentials
```

### 2. Database Setup

```bash
# Create database
createdb rural_roads

# Enable PostGIS
psql rural_roads -c "CREATE EXTENSION IF NOT EXISTS postgis;"
psql rural_roads -c "CREATE EXTENSION IF NOT EXISTS 'uuid-ossp';"

# Run schema
psql rural_roads < database/schema.sql
```

### 3. Backend Setup

```bash
cd backend
python -m venv venv
source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements.txt

# Train ML model
cd ../ml
python train_model.py

# Start Flask
cd ../backend
flask run --port 5000
```

### 4. Frontend Setup

```bash
# Replace API key placeholder in frontend
sed -i 's/{MAPPLS_API_KEY}/YOUR_ACTUAL_KEY/g' frontend/public/index.html

# Serve (any static server)
cd frontend/public
python -m http.server 3000
# Open http://localhost:3000
```

### 5. Docker (Recommended)

```bash
cp .env.example .env
# Fill in your Mappls credentials in .env

docker-compose up --build
# App available at http://localhost
# API at http://localhost:5000
```

---

## API Reference

### Authentication

```http
POST /api/auth/signup
Content-Type: application/json

{
  "username": "ramu_driver",
  "email": "ramu@example.com",
  "password": "securepass123",
  "full_name": "Ramu Kumar",
  "lang": "hi"
}

→ 201 { user, access_token, refresh_token }
```

```http
POST /api/auth/login
{ "username": "ramu_driver", "password": "securepass123" }
→ 200 { user, score, access_token, refresh_token }
```

### Submit Road

```http
POST /api/submit-road
Authorization: Bearer <token>
Content-Type: application/json

{
  "gps_points": [
    { "lat": 25.123, "lng": 82.456, "timestamp": 1700000000 },
    { "lat": 25.125, "lng": 82.461, "timestamp": 1700000060 }
  ],
  "name": "Rampur-Sisodia Link Road",
  "road_type": "rural",
  "state": "Uttar Pradesh",
  "admin_area": "Varanasi Rural"
}

→ 201 {
  "road_id": "uuid",
  "status": "verified",
  "confidence": 0.82,
  "validation": {
    "decision": "accepted",
    "confidence": 0.82,
    "violations": [],
    "notes": "Road accepted. Length: 650m, Avg speed: 28.3 km/h."
  },
  "quality_report": {
    "quality_grade": "B",
    "geometry_stats": { "length_km": 0.65, "avg_speed_kmh": 28.3 }
  }
}
```

```http
# GPX Upload
POST /api/submit-road
Authorization: Bearer <token>
Content-Type: multipart/form-data

gpx=<file.gpx>
```

### Get Roads

```http
GET /api/roads?status=verified&limit=100&bbox=77.1,28.5,77.3,28.7
→ 200 { total, roads: [ GeoJSON features... ] }
```

```http
GET /api/road/<id>
→ 200 { ...road, validations: [...], contributor: { username, trust_score } }
```

### Validation

```http
POST /api/validate-road
Authorization: Bearer <token>
{ "road_id": "uuid" }

→ 200 { validation, quality_report, agent_log }
```

```http
GET /api/validation-report
→ 200 { total_submissions, verified, rejected, acceptance_rate, total_km_verified }
```

### Leaderboard

```http
GET /api/leaderboard?limit=20
→ 200 { leaderboard: [{ rank, username, trust_score, accepted_roads, total_km_mapped, badges }] }
```

---

## AI Validation Pipeline

The 5-step pipeline runs on every road submission:

### Step 1: GPS Preprocessing
- Removes duplicate/zero coordinates
- Calls **Mappls SnapToRoad API** to snap noisy GPS points to actual road network
- Returns cleaned coordinate sequence

### Step 2: Feature Engineering
Extracts 7 features from the GPS trace:

| Feature | Description |
|---------|-------------|
| `road_length_km` | Total Haversine length |
| `avg_speed_kmh` | Mean speed from timestamps |
| `max_speed_kmh` | Peak speed (anomaly signal) |
| `curvature_index` | Mean bearing change (degrees) |
| `point_density` | Points per km |
| `max_gap_km` | Largest gap between consecutive points |
| `overlap_with_existing` | Overlap ratio with verified roads |

### Step 3: Isolation Forest
- Trained on 2,000+ normal + 200 anomalous synthetic road samples
- Contamination = 8% (expected adversarial rate)
- Outputs normalized anomaly score 0→1

### Step 4: Rule-Based Checks
Hard constraints that trigger immediate penalties:
- `max_speed > 120 km/h` → impossible speed
- `road_length < 10m` → too short (noise)
- `road_length > 200km` → single submission suspiciously long
- `max_gap > 2km` → GPS teleportation
- `point_density < 0.5/km` → sparse trace

### Step 5: Confidence Score Fusion

```
confidence = 0.40 × (1 - anomaly_score)    ← ML
           + 0.30 × (1 - violations × 0.25) ← Rules
           + 0.20 × (trust_score / 100)     ← Contributor reputation
           + 0.10 × geometry_quality_bonus  ← Point density + length
```

**Thresholds:**
- `≥ 0.65` → `accepted` (road verified)
- `0.40–0.65` → `needs_review` (flagged for human)
- `< 0.40` OR `≥ 3 violations` → `rejected`

---

## MCP Server Design

The `MCPValidatorAgent` acts as an autonomous AI agent with 9 tools:

```python
TOOLS = [
  "snap_to_road",          # Mappls SnapToRoad API
  "distance_matrix",       # Without traffic (distance_matrix)
  "distance_matrix_eta",   # With traffic (distance_matrix_eta)
  "route_adv",             # Route without traffic
  "route_eta",             # Route with traffic (ETA)
  "run_isolation_forest",  # ML anomaly detection
  "check_rule_violations", # Physics constraint checks
  "update_contributor_trust", # Bayesian trust update
  "generate_quality_report",  # Structured output
]
```

**Agent workflow for each submission:**
1. `snap_to_road` → clean GPS data
2. `run_isolation_forest` → anomaly score
3. `check_rule_violations` → hard constraints
4. `route_adv` → verify road connectivity
5. `distance_matrix` → cross-check distances
6. `generate_quality_report` → structured quality grade (A–F)
7. `update_contributor_trust` → adjust Bayesian score

---

## Offline-First Architecture

```
Device (Low Bandwidth)
├── Service Worker (Caches everything)
│   ├── Map tiles → Cache-First (long TTL)
│   ├── API reads → Stale-While-Revalidate
│   └── Road submissions → Queue in IndexedDB if offline
│
├── IndexedDB
│   └── submissions[] with synced=false flag
│
└── Background Sync
    └── On reconnect: POST all queued submissions to server
```

**Key behaviors:**
- App works fully offline after first load
- Roads drawn offline are saved to IndexedDB with `offline_created_at` timestamp
- On reconnect, Service Worker auto-syncs all queued submissions
- Users see "Saved offline — will sync when connected" toast message

---

## Contributor Trust System

Each user starts with a trust score of **50/100**.

### Update Formula (Bayesian weighted update)

```python
# On acceptance:
delta = weight × (100 - current_score) × 0.05
new_score = min(100, current_score + delta)

# On rejection:
delta = weight × current_score × 0.10
new_score = max(0, current_score - delta)

# Weight = min(confidence × 2, 1.0)
# High-confidence decisions have stronger trust impact
```

### Anti-Spam Features
- Decreases faster on rejection (10% pull-down) than it increases on acceptance (5% pull-up)
- High-confidence rejections (clearly malicious) have maximum weight
- Contributes only 20% to validation confidence → prevents trust farming

### Badges (Gamification)

| Badge | Icon | Condition |
|-------|------|-----------|
| Pathfinder | 🛤️ | First road submitted |
| Road Builder | 🏗️ | 10 accepted roads |
| Highway Hero | 🦸 | 100 accepted roads |
| Trust Champion | ⭐ | Trust score ≥ 90 |
| Kilometer Mapper | 📍 | 1 km mapped |
| Century Mapper | 🗺️ | 100 km mapped |
| Quality Guardian | 🛡️ | 95%+ acceptance rate |
| Week Warrior | 🔥 | 7-day contribution streak |

---

## Mappls API Integration

All 5 required Mappls APIs are integrated in `backend/services/mappls_service.py`:

### 1. SnapToRoad
```python
mappls_service.snap_to_road(points)
# URL: /v1/{key}/snap_to_road
# Cleans noisy GPS before AI validation
```

### 2. Distance Matrix (without traffic)
```python
mappls_service.distance_matrix(origins, destinations, with_traffic=False)
# Resource: distance_matrix
```

### 3. Distance Matrix ETA (with traffic)
```python
mappls_service.distance_matrix(origins, destinations, with_traffic=True)
# Resource: distance_matrix_eta
```

### 4. Route (without traffic)
```python
mappls_service.get_route(origin, destination, with_traffic=False)
# Resource: route_adv
```

### 5. Route ETA (with traffic)
```python
mappls_service.get_route(origin, destination, with_traffic=True)
# Resource: route_eta
```

Dynamic switching between traffic/non-traffic modes is done by changing the `resource` parameter in the URL.

---

## Deployment

### Production (Docker)

```bash
# 1. Set environment variables
cp .env.example .env
nano .env   # Fill in production values

# 2. Train ML model
cd ml && python train_model.py && cd ..

# 3. Launch all services
docker-compose up -d --build

# 4. Check logs
docker-compose logs -f backend
```

### Manual Production

```bash
# Gunicorn with 4 workers
cd backend
gunicorn -w 4 -b 0.0.0.0:5000 --timeout 120 "app:create_app()"

# Nginx config: proxy /api/* to :5000, serve frontend at /
```

---

## Demo Script (3 Minutes)

### Minute 1: Problem & App Overview
- Show the map with verified (green) / pending (amber) / rejected (red) roads
- Explain: "Hundreds of thousands of rural roads in India are unmapped"
- Show mobile-first UI — designed for low-spec Android devices

### Minute 2: Live Road Submission + AI Validation
1. Click "Draw" tool, draw a road on map near a rural area
2. Fill in road name, type, state
3. Click "Submit Road"
4. Show AI validation result:
   - Confidence score
   - Quality grade (A/B/C)
   - Rule violations (if any)
   - Anomaly score from Isolation Forest

### Minute 3: Trust System + MCP Agent
- Open Profile tab → show trust score and badges
- Open Admin tab → show flagged roads, system stats
- Explain MCP agent: "5 Mappls API tools + ML model run autonomously on every submission"
- Show leaderboard → gamification drives contribution quality

---

## Judging Criteria Checklist

| Criterion | Implementation |
|-----------|----------------|
| ✅ Noise/outlier detection | Isolation Forest + 6 rule-based checks |
| ✅ Offline-first architecture | Service Worker + IndexedDB + Background Sync |
| ✅ Contributor incentive mechanism | Bayesian trust + 8 badge types + leaderboard |
| ✅ MCP validation agent design | MCPValidatorAgent with 9 tools, structured reports |
| ✅ ≥5 Mappls API tools | SnapToRoad, distance_matrix, distance_matrix_eta, route_adv, route_eta |
| ✅ Field contribution app | Mobile-first PWA with draw + GPX upload |
| ✅ Admin validation dashboard | Flagged roads, stats, approve/reject |
| ✅ Multilingual support | English + Hindi (i18n system) |

---

## License

MIT License — Built for Smart India Hackathon PS-08
