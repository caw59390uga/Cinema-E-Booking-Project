"""Recommendations route for the MAIN backend (put this file in backend/).

GET /api/recommendations   (works logged in or logged out)
  1. builds the anonymous summary from the database (models.build_recommendation_payload)
  2. sends ONLY that summary to the separate Recommendation Service
  3. returns the picks with poster/status added from our own movies collection
If the service is down or slow, it falls back to the most popular movies so the page never breaks.

Register it in app.py, next to the other blueprints:
    from recommendation_api import make_recommendation_blueprint
    app.register_blueprint(make_recommendation_blueprint(db))
"""
import os

import requests
from flask import Blueprint, current_app, jsonify

from account_security import read_authenticated_user
from models import build_recommendation_payload

SERVICE_URL = os.getenv("RECOMMENDATION_URL", "http://127.0.0.1:5001/recommend")
TIMEOUT_SECONDS = 30     # a bit longer than the service's own AI timeout (25s)
HOW_MANY = 3


def _popularity_fallback(payload):
    """Used only when the Recommendation Service can't be reached."""
    rank = {p["title"]: p["orders"] for p in payload.get("popular", [])}
    ordered = sorted(payload.get("candidates", []), key=lambda c: (-rank.get(c["title"], 0), c["title"]))
    return [{"tmdb_id": c["tmdb_id"], "title": c["title"], "reason": "Popular with other moviegoers."}
            for c in ordered[:HOW_MANY]]


def make_recommendation_blueprint(db):
    bp = Blueprint("recommendation_api", __name__, url_prefix="/api")

    @bp.get("/recommendations")
    def recommendations():
        try:
            user = read_authenticated_user(db["users"])
            payload = build_recommendation_payload(db, user.get("userId") if user else None)
            source = "service"
            try:
                reply = requests.post(SERVICE_URL, json=payload, timeout=TIMEOUT_SECONDS)
                reply.raise_for_status()
                picks = reply.json().get("recommendations", [])
                source = reply.json().get("source", "service")
            except Exception:
                current_app.logger.warning("Recommendation service unavailable; using popularity fallback")
                picks, source = _popularity_fallback(payload), "fallback"

            movies = {m["tmdb_id"]: m for m in db["movies"].find(
                {"tmdb_id": {"$in": [p.get("tmdb_id") for p in picks]}}, {"_id": 0})}
            result = [{"tmdb_id": p["tmdb_id"], "title": p.get("title", ""), "reason": p.get("reason", ""),
                       "poster_url": movies.get(p["tmdb_id"], {}).get("poster_url", ""),
                       "status": movies.get(p["tmdb_id"], {}).get("status", "")}
                      for p in picks if p.get("tmdb_id") in movies]
            return jsonify({"recommendations": result, "source": source}), 200
        except Exception:
            current_app.logger.exception("Unable to build recommendations")
            return jsonify({"error": "Unable to load recommendations."}), 500

    return bp
