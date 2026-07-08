"""
server.py — PlanCraft backend

A small Flask server that:
  1. Serves the static website (index.html, plan_data.js)
  2. Exposes POST /api/generate-plan, which runs the REAL geometry engine
     (geometry.py + layout_engine.py + renderer.py + floorplan.py) to produce
     an architecturally correct floor plan SVG.

No LLM. No API key. No external network calls at all. Every plan is computed
deterministically from your polygon + preferences using Shapely geometry.

Run:
    pip install -r requirements.txt
    python server.py

Then open http://localhost:5000
"""

import os
import logging
from collections import defaultdict
import time

from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS

from floorplan import generate as engine_generate

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("plancraft")

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")

app = Flask(__name__, static_folder=None)
CORS(app)

# ── Simple in-memory rate limiter: {ip: [timestamps]} ──────────────────────────
_requests_by_ip = defaultdict(list)
RATE_LIMIT = 60         # generous — this is free local compute, not a paid API
RATE_WINDOW = 60 * 10   # per 10 minutes


def _rate_limited(ip: str) -> bool:
    now = time.time()
    window_start = now - RATE_WINDOW
    _requests_by_ip[ip] = [t for t in _requests_by_ip[ip] if t > window_start]
    if len(_requests_by_ip[ip]) >= RATE_LIMIT:
        return True
    _requests_by_ip[ip].append(now)
    return False


FLOOR_LABELS = ["Ground Floor", "First Floor", "Second Floor", "Third Floor",
                "Fourth Floor", "Fifth Floor"]


def parse_polygon_string(raw: str):
    """
    Parse a polygon string like '0,0 -> 30,0 -> 30,18 -> 0,18'
    or '0,0\n30,0\n30,18\n0,18' into a list of (x, y) tuples.
    """
    raw = raw.replace("->", " ").replace(";", " ").replace("\n", " ")
    tokens = [t.strip() for t in raw.split() if t.strip()]
    pts = []
    for tok in tokens:
        x_str, y_str = tok.split(",")
        pts.append((float(x_str), float(y_str)))
    return pts


# ── Routes ─────────────────────────────────────────────────────────────────────

@app.route("/")
def serve_index():
    return send_from_directory(STATIC_DIR, "index.html")


@app.route("/<path:filename>")
def serve_static(filename):
    return send_from_directory(STATIC_DIR, filename)


@app.route("/api/generate-plan", methods=["POST"])
def generate_plan():
    ip = request.headers.get("X-Forwarded-For", request.remote_addr)
    if _rate_limited(ip):
        return jsonify({
            "error": "Rate limited",
            "message": f"Max {RATE_LIMIT} requests per {RATE_WINDOW // 60} minutes. Try again shortly.",
        }), 429

    params = request.get_json(force=True, silent=True) or {}

    # ── Validate ──────────────────────────────────────────────────────────────
    try:
        floors = int(params.get("floors", 1))
        bedrooms = int(params.get("bedrooms", 2))
        bathrooms = int(params.get("bathrooms", 1))
        style = params.get("style", "spacious")
        toggles = params.get("toggles", {})
        shape = params.get("shape", "rect")
    except (TypeError, ValueError):
        return jsonify({"error": "Invalid input", "message": "Malformed request body"}), 400

    if not (1 <= floors <= 6):
        return jsonify({"error": "Invalid input", "message": "floors must be 1-6"}), 400
    if not (1 <= bedrooms <= 10):
        return jsonify({"error": "Invalid input", "message": "bedrooms must be 1-10"}), 400
    if not (1 <= bathrooms <= 8):
        return jsonify({"error": "Invalid input", "message": "bathrooms must be 1-8"}), 400
    if style not in ("compact", "spacious", "efficient"):
        style = "spacious"

    engine_kwargs = dict(
        floors=floors,
        bedrooms=bedrooms,
        bathrooms=bathrooms,
        has_kitchen=bool(toggles.get("kitchen", True)),
        has_dining=bool(toggles.get("dining", True)),
        has_living=bool(toggles.get("living", True)),
        has_study=bool(toggles.get("study", False)),
        has_garage=bool(toggles.get("garage", False)),
        style=style,
        seed=int(params.get("seed", 42)),
    )

    # ── Shape: rectangle vs polygon ──────────────────────────────────────────
    if shape == "rect":
        try:
            width = float(params.get("width", 28))
            height = float(params.get("height", 32))
        except (TypeError, ValueError):
            return jsonify({"error": "Invalid input", "message": "width/height must be numbers"}), 400
        if not (8 <= width <= 200) or not (8 <= height <= 200):
            return jsonify({"error": "Invalid input", "message": "width/height must be 8-200 ft"}), 400
        engine_kwargs["width"] = width
        engine_kwargs["height"] = height
    else:
        raw_poly = params.get("polygon", "")
        try:
            pts = parse_polygon_string(raw_poly)
        except Exception:
            return jsonify({
                "error": "Invalid input",
                "message": "Could not parse polygon. Use 'x1,y1 -> x2,y2 -> ...' format.",
            }), 400
        if len(pts) < 3:
            return jsonify({
                "error": "Invalid input",
                "message": "Polygon needs at least 3 vertices.",
            }), 400
        engine_kwargs["polygon"] = pts

    # ── Run the real geometry engine ─────────────────────────────────────────
    try:
        svgs = engine_generate(**engine_kwargs)   # {floor_index: svg_string}
    except Exception as e:
        log.exception("Engine failed to generate plan")
        return jsonify({
            "error": "Generation failed",
            "message": f"The layout engine could not produce a plan for this input: {e}",
        }), 422

    if not svgs:
        return jsonify({
            "error": "Generation failed",
            "message": "The layout engine returned no floors — check your polygon/preferences.",
        }), 422

    floors_out = []
    for idx in sorted(svgs.keys()):
        label = FLOOR_LABELS[idx] if idx < len(FLOOR_LABELS) else f"Floor {idx}"
        floors_out.append({"floor": idx, "label": label, "svg": svgs[idx]})

    title = f"{bedrooms}-BHK {style.capitalize()} · {floors} Floor{'s' if floors > 1 else ''}"

    return jsonify({"title": title, "floors": floors_out})


@app.route("/api/health")
def health():
    return jsonify({"status": "ok", "engine": "shapely-geometry", "llm_used": False})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    log.info(f"PlanCraft server starting on http://localhost:{port}")
    log.info("Using the real geometry engine — no API key needed.")
    app.run(host="0.0.0.0", port=port, debug=os.environ.get("DEBUG") == "1")
