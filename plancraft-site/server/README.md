# PlanCraft Backend Server

A minimal Flask server that runs the floor-plan layout engine and serves the
website. No LLM, no API key, no external network calls — every plan is
computed locally with Shapely polygon geometry.

```
Browser  →  POST /api/generate-plan  →  this Flask server  →  Shapely geometry engine
         ←  { title, floors: [...] }  ←  (all local, no network calls)
```

## Setup

```bash
cd server
pip install -r requirements.txt
python server.py
```

Open **http://localhost:5000** — the server serves the website AND the API
from the same process, so there's nothing else to run.

## Configuration (environment variables)

| Variable | Default | Description |
|---|---|---|
| `PORT` | `5000` | Server port |
| `DEBUG` | unset | Set to `1` for Flask debug mode |

## Endpoints

### `POST /api/generate-plan`
Body (JSON):
```json
{
  "shape": "rect",
  "width": 28,
  "height": 32,
  "floors": 2,
  "bedrooms": 3,
  "bathrooms": 2,
  "style": "spacious",
  "toggles": { "kitchen": true, "dining": true, "living": true, "study": false, "garage": false }
}
```
For non-rectangle shapes, send `"shape": "lshape"` (or `tshape`/`custom`) and
`"polygon": "0,0 -> 30,0 -> 30,18 -> 15,18 -> 15,35 -> 0,35"` instead of
`width`/`height`.

Response:
```json
{
  "title": "3-BHK Spacious",
  "floors": [
    { "floor": 0, "label": "Ground Floor", "svg": "<svg>...</svg>" },
    { "floor": 1, "label": "First Floor",  "svg": "<svg>...</svg>" }
  ]
}
```

Error responses use `{ "error": "...", "message": "..." }` with status codes:
- `400` invalid input (out-of-range floors/bedrooms/bathrooms, malformed polygon)
- `429` rate limited (60 requests / 10 min per IP by default)
- `422` the layout engine could not produce a plan for the given input
- `500` unexpected server error

### `GET /api/health`
Quick check that the server is up:
```json
{ "status": "ok", "engine": "shapely-geometry", "llm_used": false }
```

## Rate limiting

A simple in-memory limiter caps each IP at 60 requests per 10 minutes
(`RATE_LIMIT` / `RATE_WINDOW` constants in `server.py`) — generous, since
generation is free local compute, not a paid API call. This resets if the
server restarts and doesn't share state across multiple server instances —
fine for a single small deployment, but swap in Redis-backed limiting
(e.g. `flask-limiter` with a Redis backend) before scaling out.

## Deploying

Any host that runs a long-lived Python process works:

- **Render / Railway / Fly.io** — push this folder, no environment variables
  needed, deploy.
- **A VPS** — run behind `gunicorn` + `nginx`:
  ```bash
  pip install gunicorn
  gunicorn -w 2 -b 0.0.0.0:5000 server:app
  ```
- **Docker** — see `../Dockerfile`.
