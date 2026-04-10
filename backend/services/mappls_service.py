"""
Mappls API Service
==================
Centralised wrapper for all Mappls REST API calls:
  - OAuth token management
  - SnapToRoad API
  - Distance Matrix (with / without traffic)
  - Routing (with / without traffic)
  - Geocoding
"""

import os
import time
import logging
import requests
from typing import Optional
from flask import current_app

logger = logging.getLogger(__name__)

# ── Constants ────────────────────────────────────────────────────────────────
MAPPLS_TOKEN_URL  = "https://outpost.mappls.com/api/security/oauth/token"
MAPPLS_BASE_URL   = "https://apis.mappls.com/advancedmaps/v1"
MAPPLS_REST_URL   = "https://apis.mappls.com/advancedmaps/api/v1"

# SnapToRoad endpoint
SNAP_TO_ROAD_URL  = "https://apis.mappls.com/advancedmaps/v1/{key}/snap_to_road"

# Distance Matrix endpoints (resource changes for traffic)
DISTANCE_MATRIX_URL = "https://apis.mappls.com/advancedmaps/v1/{key}/{resource}"

# Routing endpoints (resource changes for traffic)
ROUTING_URL = "https://apis.mappls.com/advancedmaps/api/v1/{resource}"

GEOCODE_URL = "https://atlas.mappls.com/api/places/geocode"


class MapplsTokenManager:
    """Thread-safe OAuth2 token cache for Mappls API."""

    _token: Optional[str] = None
    _expires_at: float = 0.0

    @classmethod
    def get_token(cls) -> str:
        if cls._token and time.time() < cls._expires_at - 60:
            return cls._token
        cls._token, cls._expires_at = cls._fetch_token()
        return cls._token

    @classmethod
    def _fetch_token(cls):
        client_id     = current_app.config.get("MAPPLS_CLIENT_ID")
        client_secret = current_app.config.get("MAPPLS_CLIENT_SECRET")

        resp = requests.post(
            MAPPLS_TOKEN_URL,
            data={
                "grant_type": "client_credentials",
                "client_id": client_id,
                "client_secret": client_secret,
            },
            timeout=10,
        )
        resp.raise_for_status()
        data = resp.json()
        expires_in = data.get("expires_in", 3600)
        return data["access_token"], time.time() + expires_in


class MapplsService:
    """High-level Mappls API service."""

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({"Content-Type": "application/json"})

    @property
    def api_key(self) -> str:
        return current_app.config.get("MAPPLS_API_KEY", "")

    @property
    def auth_header(self) -> dict:
        token = MapplsTokenManager.get_token()
        return {"Authorization": f"Bearer {token}"}

    # ── SnapToRoad ────────────────────────────────────────────────────────────

    def snap_to_road(
        self,
        points: list[dict],          # [{"lat": 28.5, "lng": 77.1}, ...]
        timestamps: Optional[list[int]] = None,
    ) -> dict:
        """
        Snap noisy GPS points to the nearest road using Mappls SnapToRoad API.
        Returns snapped coordinates plus metadata.
        """
        url = SNAP_TO_ROAD_URL.format(key=self.api_key)

        # Format: "lat1,lng1;lat2,lng2;..."
        pts_str = ";".join(f"{p['lat']},{p['lng']}" for p in points)

        params = {
            "pts": pts_str,
            "timestamps": ";".join(map(str, timestamps)) if timestamps else None,
        }
        params = {k: v for k, v in params.items() if v is not None}

        try:
            resp = self.session.get(url, params=params, timeout=15)
            resp.raise_for_status()
            data = resp.json()

            snapped = []
            if data.get("responseCode") == 200 and "snappedPoints" in data:
                for sp in data["snappedPoints"]:
                    snapped.append({
                        "lat": sp["location"]["lat"],
                        "lng": sp["location"]["lng"],
                        "original_index": sp.get("originalIndex"),
                        "distance_from_original": sp.get("distance", 0),
                    })
            return {"success": True, "snapped_points": snapped, "raw": data}
        except requests.RequestException as e:
            logger.error(f"SnapToRoad API error: {e}")
            return {"success": False, "error": str(e), "snapped_points": points}

    # ── Distance Matrix ───────────────────────────────────────────────────────

    def distance_matrix(
        self,
        origins: list[str],       # ["lat,lng", "lat,lng"]
        destinations: list[str],
        with_traffic: bool = False,
    ) -> dict:
        """
        Get distance & duration matrix.
        without_traffic → resource = distance_matrix
        with_traffic    → resource = distance_matrix_eta
        """
        resource = "distance_matrix_eta" if with_traffic else "distance_matrix"
        url = DISTANCE_MATRIX_URL.format(key=self.api_key, resource=resource)

        params = {
            "origins": "|".join(origins),
            "destinations": "|".join(destinations),
        }

        try:
            resp = self.session.get(
                url, params=params, headers=self.auth_header, timeout=20
            )
            resp.raise_for_status()
            data = resp.json()
            return {
                "success": True,
                "with_traffic": with_traffic,
                "resource_used": resource,
                "rows": data.get("rows", []),
                "raw": data,
            }
        except requests.RequestException as e:
            logger.error(f"Distance Matrix API error: {e}")
            return {"success": False, "error": str(e)}

    # ── Routing ───────────────────────────────────────────────────────────────

    def get_route(
        self,
        origin: str,          # "lat,lng"
        destination: str,
        waypoints: Optional[list[str]] = None,
        with_traffic: bool = False,
        alternatives: bool = False,
    ) -> dict:
        """
        Get route between two points.
        without_traffic → resource = route_adv
        with_traffic    → resource = route_eta
        """
        resource = "route_eta" if with_traffic else "route_adv"
        url = ROUTING_URL.format(resource=resource)

        coords = origin
        if waypoints:
            coords += "|" + "|".join(waypoints)
        coords += "|" + destination

        params = {
            "pts": coords,
            "geometries": "geojson",
            "steps": "false",
            "alternatives": "true" if alternatives else "false",
        }

        try:
            resp = self.session.get(
                url, params=params, headers=self.auth_header, timeout=20
            )
            resp.raise_for_status()
            data = resp.json()

            routes = []
            for r in data.get("routes", []):
                routes.append({
                    "distance_meters": r.get("distance"),
                    "duration_seconds": r.get("duration"),
                    "geometry": r.get("geometry"),
                    "legs": r.get("legs", []),
                })
            return {
                "success": True,
                "with_traffic": with_traffic,
                "resource_used": resource,
                "routes": routes,
            }
        except requests.RequestException as e:
            logger.error(f"Routing API error: {e}")
            return {"success": False, "error": str(e)}

    # ── Geocoding ─────────────────────────────────────────────────────────────

    def geocode(self, address: str) -> dict:
        """Forward geocode an address string to lat/lng."""
        try:
            resp = self.session.get(
                GEOCODE_URL,
                params={"address": address, "itemCount": 1},
                headers=self.auth_header,
                timeout=10,
            )
            resp.raise_for_status()
            data = resp.json()

            results = data.get("copResults", [])
            if results:
                loc = results[0]
                return {
                    "success": True,
                    "lat": float(loc.get("latitude", 0)),
                    "lng": float(loc.get("longitude", 0)),
                    "formatted_address": loc.get("formattedAddress", ""),
                }
            return {"success": False, "error": "No results found"}
        except requests.RequestException as e:
            logger.error(f"Geocode API error: {e}")
            return {"success": False, "error": str(e)}

    # ── Helpers ───────────────────────────────────────────────────────────────

    def road_connectivity_check(
        self,
        road_geojson: dict,
        existing_network_sample: list[str],
    ) -> dict:
        """
        Check if submitted road connects to the existing road network by
        routing from start/end to nearest known points.
        """
        coords = road_geojson.get("coordinates", [])
        if len(coords) < 2:
            return {"connected": False, "reason": "Too few points"}

        start = f"{coords[0][1]},{coords[0][0]}"
        end   = f"{coords[-1][1]},{coords[-1][0]}"

        if not existing_network_sample:
            return {"connected": "unknown", "reason": "No reference network"}

        anchor = existing_network_sample[0]
        result = self.distance_matrix(
            origins=[start, end],
            destinations=[anchor],
            with_traffic=False,
        )

        if result["success"]:
            rows = result.get("rows", [])
            distances = [
                row["elements"][0].get("distance", {}).get("value", 999999)
                for row in rows
                if row.get("elements")
            ]
            min_dist = min(distances) if distances else 999999
            return {
                "connected": min_dist < 5000,   # within 5km of known road
                "min_distance_m": min_dist,
            }

        return {"connected": "unknown", "reason": result.get("error")}


# Singleton instance
mappls_service = MapplsService()
