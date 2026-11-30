"""
Cinema Recommendation Service - a small, separate Flask app (runs on its own port).

    POST /recommend   body: the anonymous payload from the main backend
    GET  /health

It never touches the database and never receives names, emails, ids, orders or
payment data - only the summarized payload described in recommender.py.
Run:  python app.py        (listens on 127.0.0.1:5001)
"""
import os

from dotenv import load_dotenv
from flask import Flask, jsonify, request

load_dotenv()

from recommender import recommend  # noqa: E402  (after load_dotenv so the key is available)

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 512 * 1024      # reject oversized requests


@app.get("/health")
def health():
    return jsonify({"status": "ok", "ai_key_configured": bool(os.getenv("GEMINI_API_KEY"))}), 200


@app.post("/recommend")
def recommend_route():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or not isinstance(payload.get("candidates"), list):
        return jsonify({"error": "Send JSON with a 'candidates' list."}), 400
    if not isinstance(payload.get("preferences", {}), dict) or not isinstance(payload.get("popular", []), list):
        return jsonify({"error": "Invalid 'preferences' or 'popular'."}), 400
    picks, source = recommend(payload)
    return jsonify({"recommendations": picks, "source": source}), 200


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.getenv("RECOMMENDATION_PORT", "5001")), debug=False)
