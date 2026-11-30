"""
Recommendation logic (the "brain" of the Recommendation Service).

Input  (from the main backend; contains NO personal data):
    {"preferences": {"favorite_titles": [...], "favorite_genres": {genre: n},
                     "booked_genres": {genre: n}},
     "popular":     [{"title", "genre", "orders"}],
     "candidates":  [{"tmdb_id", "title", "genre", "rating", "status", "synopsis"}]}

Output: [{"tmdb_id", "title", "reason"}, ...], plus which method produced them.

Design (Adapter pattern): the rest of the system only ever calls recommend().
Gemini is one adapter behind it; the rule-based fallback is the other. To use a
different AI provider, only ask_gemini() has to change.
"""
import json
import os
import time

import requests

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DEFAULT_MODEL = "gemini-3.5-flash"      # override in .env; several models can be listed, comma separated
GEMINI_TIMEOUT_SECONDS = 12        # longest wait for one Gemini call
GEMINI_TOTAL_BUDGET_SECONDS = 24   # longest wait across all models/retries (backend waits 30s)
HOW_MANY = 3


# ----------------------------------------------------------------------
# Rule-based fallback (always works, no network)
# ----------------------------------------------------------------------
def fallback_recommend(payload, how_many=HOW_MANY):
    prefs = payload.get("preferences") or {}
    fav = prefs.get("favorite_genres") or {}
    booked = prefs.get("booked_genres") or {}
    popular = payload.get("popular") or []
    top_orders = max([p.get("orders", 0) for p in popular] or [0])
    popularity = {p.get("title"): p.get("orders", 0) for p in popular}
    has_taste = bool(fav or booked)

    scored = []
    for movie in payload.get("candidates") or []:
        genre = movie.get("genre", "")
        taste = 3 * fav.get(genre, 0) + 2 * booked.get(genre, 0)
        buzz = popularity.get(movie.get("title"), 0) / top_orders if top_orders else 0
        running = 0.5 if movie.get("status") == "Currently Running" else 0
        scored.append((taste + buzz + running, movie.get("title", ""), movie, taste, buzz))
    scored.sort(key=lambda row: (-row[0], row[1]))

    picks = []
    for _, _, movie, taste, buzz in scored[:how_many]:
        if taste > 0:
            reason = f"You like {movie.get('genre', 'this genre')} movies."
        elif buzz > 0:
            reason = "Popular with other moviegoers right now."
        elif has_taste:
            reason = "Something a little different to try."
        else:
            reason = "A great pick to start with."
        picks.append({"tmdb_id": movie.get("tmdb_id"), "title": movie.get("title", ""), "reason": reason})
    return picks


# ----------------------------------------------------------------------
# Gemini adapter
# ----------------------------------------------------------------------
def _build_prompt(payload, how_many):
    candidates = [{"tmdb_id": c.get("tmdb_id"), "title": c.get("title"), "genre": c.get("genre"),
                   "rating": c.get("rating"), "status": c.get("status"),
                   "synopsis": (c.get("synopsis") or "")[:200]}
                  for c in payload.get("candidates") or []]
    return (
        f"You recommend movies for a cinema website. Pick exactly {how_many} movies from the "
        "CANDIDATES list for this moviegoer, based on their taste summary and what is popular.\n"
        "Rules: only use movies from CANDIDATES; copy each tmdb_id exactly; give each a short, "
        "friendly reason (max 20 words) that does not mention personal data.\n"
        'Reply with JSON only: [{"tmdb_id": 123, "reason": "..."}]\n\n'
        f"TASTE SUMMARY: {json.dumps(payload.get('preferences') or {})}\n"
        f"POPULAR RIGHT NOW: {json.dumps(payload.get('popular') or [])}\n"
        f"CANDIDATES: {json.dumps(candidates)}\n")


def _call_gemini(model, key, payload, how_many, timeout, low_thinking=True):
    config = {"responseMimeType": "application/json", "temperature": 0.4}
    if low_thinking:                       # a short answer doesn't need long "thinking" (much faster)
        config["thinkingConfig"] = {"thinkingLevel": "low"}
    response = requests.post(
        GEMINI_URL.format(model=model),
        headers={"x-goog-api-key": key, "Content-Type": "application/json"},
        json={"contents": [{"parts": [{"text": _build_prompt(payload, how_many)}]}],
              "generationConfig": config},
        timeout=timeout)
    if response.status_code == 400 and low_thinking:
        # this model doesn't accept the thinking setting: ask again without it
        return _call_gemini(model, key, payload, how_many, timeout, low_thinking=False)
    response.raise_for_status()
    text = response.json()["candidates"][0]["content"]["parts"][0]["text"]
    data = json.loads(text)
    if isinstance(data, dict):                 # tolerate {"recommendations": [...]}
        data = data.get("recommendations", [])
    if not isinstance(data, list):
        raise ValueError("Gemini did not return a list")
    return data


def ask_gemini(payload, how_many=HOW_MANY):
    """
    Returns a list of {"tmdb_id", "reason"} from Gemini, or raises if every attempt fails.
    GEMINI_MODEL can hold several models separated by commas; they are tried in order, and
    a busy model (503/429) is retried once before moving on.
    """
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        raise RuntimeError("GEMINI_API_KEY is not set")
    models = [m.strip() for m in os.getenv("GEMINI_MODEL", DEFAULT_MODEL).split(",") if m.strip()] or [DEFAULT_MODEL]
    last_error = None
    deadline = time.monotonic() + GEMINI_TOTAL_BUDGET_SECONDS
    for model in models:
        for attempt in range(2):
            remaining = deadline - time.monotonic()
            if remaining < 2:
                raise last_error or requests.exceptions.Timeout("out of time")
            try:
                return _call_gemini(model, key, payload, how_many, min(GEMINI_TIMEOUT_SECONDS, remaining))
            except requests.exceptions.HTTPError as error:
                last_error = error
                busy = error.response is not None and error.response.status_code in (429, 500, 503)
                print(f"[recommendation] {model} returned "
                      f"{error.response.status_code if error.response is not None else '?'}")
                if not busy:
                    break                       # a wrong model name or key won't fix itself
                time.sleep(1)
            except requests.exceptions.Timeout as error:
                last_error = error
                print(f"[recommendation] {model} timed out")
                break                           # go to the next model rather than wait again
            except Exception as error:          # bad JSON ...
                last_error = error
                break
    raise last_error


def _validated(ai_picks, payload, how_many):
    """Keep only real, distinct candidates; models sometimes invent movies."""
    by_id = {c.get("tmdb_id"): c for c in payload.get("candidates") or []}
    picks, seen = [], set()
    for item in ai_picks:
        if not isinstance(item, dict):
            continue
        movie = by_id.get(item.get("tmdb_id"))
        if movie is None or movie["tmdb_id"] in seen:
            continue
        seen.add(movie["tmdb_id"])
        reason = str(item.get("reason") or "").strip()[:160] or "Picked for you."
        picks.append({"tmdb_id": movie["tmdb_id"], "title": movie.get("title", ""), "reason": reason})
    return picks[:how_many]


# ----------------------------------------------------------------------
# The one function the rest of the system calls
# ----------------------------------------------------------------------
def recommend(payload, how_many=HOW_MANY):
    """Returns (recommendations, source) where source is "ai", "ai+fallback" or "fallback"."""
    if not (payload.get("candidates") or []):
        return [], "fallback"
    try:
        picks = _validated(ask_gemini(payload, how_many), payload, how_many)
    except Exception as error:                  # no key, timeout, rate limit, bad JSON ...
        print(f"[recommendation] Gemini unavailable ({type(error).__name__}); using fallback")
        return fallback_recommend(payload, how_many), "fallback"
    if len(picks) == how_many:
        return picks, "ai"
    used = {p["tmdb_id"] for p in picks}        # top up if the AI gave too few valid picks
    extra = [p for p in fallback_recommend(payload, how_many + len(picks)) if p["tmdb_id"] not in used]
    combined = picks + extra[:how_many - len(picks)]
    return combined, ("ai+fallback" if picks else "fallback")
