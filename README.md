# PlanCraft — Floor Plan Generator (site + real geometry backend)

A complete website backed by a real geometric layout engine. No AI model
generates the floor plans — Shapely polygon math does.

## Structure
```
plancraft-site/
├── index.html          ← the website (frontend)
├── plan_data.js         ← bundled sample floor plans (used if server is down)
└── server/
    ├── server.py         ← Flask app — routes, validation, rate limiting
    ├── geometry.py        ← Shapely polygon utilities
    ├── layout_engine.py    ← preference-driven room placement algorithm
    ├── renderer.py         ← SVG drawing (walls, doors, windows, stairs)
    ├── floorplan.py        ← public generate() API
    ├── requirements.txt
    └── README.md           ← backend-specific docs
```

## Quick start

```bash
cd plancraft-site/server
pip install -r requirements.txt
python server.py
```

Open **http://localhost:5000**. No API key, no signup, no environment
variables required — it's pure local computation.

## How it works

```
Browser  →  POST /api/generate-plan  →  Flask server  →  Shapely geometry engine
         ←  { title, floors: [...] }  ←  (all local, no network calls)
```

1. You submit a plot shape (rectangle or custom polygon) + preferences
   (bedrooms, bathrooms, floors, style, optional rooms)
2. The server validates the input, then calls `floorplan.generate(...)`
3. The engine slices your polygon into weighted regions, scores every
   possible (region, room-type) assignment against your preferences, and
   picks the best placement
4. The renderer draws the result as clean SVG — real walls, doors, windows,
   dimension lines, staircases
5. If anything fails (server down, bad input), the frontend automatically
   falls back to one of 9 pre-rendered example plans in `plan_data.js`, so
   the demo never looks broken

## Why this replaced the earlier LLM version

The previous version asked an AI model to describe a floor plan in SVG from
a text prompt. That's pattern-matching what floor plans generally look
like — it doesn't actually solve the geometry, so it could produce
overlapping rooms or ignore the real plot shape. This version runs the
actual layout algorithm, so every plan is geometrically valid and
reproducible.

## Deploying

Because there's no external API dependency, deployment is simpler than
before:

- **Render / Railway / Fly.io** — push the repo, no environment variables
  needed, deploy
- **A VPS** — `gunicorn -w 2 -b 0.0.0.0:5000 server:app` behind nginx
- **Docker** — see `Dockerfile`

Static-only hosts (Netlify Drop, GitHub Pages) will serve the HTML fine but
`/api/generate-plan` won't exist there — the site will always show the
bundled fallback plans. Use one of the options above for live generation.

## Customizing
- Colors, type, spacing: CSS custom properties at the top of `index.html`
- Layout rules (which rooms go where, area weights, style presets):
  `server/layout_engine.py`
- SVG appearance (wall thickness, colors, symbols): `server/renderer.py`
