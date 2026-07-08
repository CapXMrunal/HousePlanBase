"""
renderer.py — SVG renderer for polygon-based multi-floor plans.

Converts PlacedRoom lists into clean architectural SVG drawings,
one drawing per floor, with walls, doors, windows, staircases,
dimension annotations, and a compass rose.
"""

from __future__ import annotations
from typing import List, Dict, Tuple, Optional
import math

from shapely.geometry import Polygon, LinearRing, LineString, MultiPolygon
from shapely.ops import unary_union

from geometry import PlacedRoom, bbox, centroid, poly_width, poly_height, Pt


# ── Render constants ───────────────────────────────────────────────────────────
SCALE       = 22      # px per foot
MARGIN      = 75      # px around the plan for dimension lines
WALL_OUTER  = 7       # outer wall stroke width (px)
WALL_INNER  = 4       # inner wall stroke width (px)
DOOR_FT     = 2.8     # door opening (feet)
WIN_FT      = 3.0     # window opening (feet)
STAIR_STEPS = 10

PALETTE = {
    'wall':       '#1a3a8a',
    'wall_lite':  '#3355bb',
    'room_bg':    '#ffffff',
    'stair_bg':   '#dce6f5',
    'label':      '#1a3a8a',
    'sublabel':   '#6677aa',
    'dim':        '#444455',
    'window':     '#88aadd',
    'door_arc':   '#2244aa',
    'compass':    '#1a3a8a',
    'bg':         '#f4f6fc',
    'title':      '#0d2060',
    'floor_band': '#e8edf8',
}


# ── Helpers ────────────────────────────────────────────────────────────────────

def _s(v: float) -> float:
    """Feet → SVG pixels."""
    return v * SCALE


def _fmt(v: float) -> str:
    """Decimal feet → 25'-6" notation."""
    f = int(v)
    i = round((v - f) * 12)
    return f"{f}'" if i == 0 else f"{f}'-{i}\""


def _pts_to_svg(pts: List[Pt], ox: float, oy: float) -> str:
    return " ".join(f"{ox + _s(x):.1f},{oy + _s(y):.1f}" for x, y in pts)


def _poly_to_svg_path(poly: Polygon, ox: float, oy: float) -> str:
    coords = list(poly.exterior.coords)
    d = "M " + " L ".join(f"{ox+_s(x):.1f} {oy+_s(y):.1f}" for x, y in coords[:-1]) + " Z"
    # Add holes
    for interior in poly.interiors:
        ic = list(interior.coords)
        d += " M " + " L ".join(f"{ox+_s(x):.1f} {oy+_s(y):.1f}" for x, y in ic[:-1]) + " Z"
    return d


def _arrow_marker(color: str = '#444455') -> str:
    return f'''<marker id="arr" markerWidth="6" markerHeight="6" refX="3" refY="3" orient="auto">
  <path d="M0,1 L0,5 L5,3 z" fill="{color}"/>
</marker>'''


def _dim_line_h(x1, y1, x2, label, offset=28) -> str:
    """Horizontal dimension line above y1."""
    mx = (x1 + x2) / 2
    return (
        f'<line x1="{x1}" y1="{y1}" x2="{x1}" y2="{y1-offset+5}" stroke="{PALETTE["dim"]}" stroke-width="1" stroke-dasharray="3,2"/>'
        f'<line x1="{x2}" y1="{y1}" x2="{x2}" y2="{y1-offset+5}" stroke="{PALETTE["dim"]}" stroke-width="1" stroke-dasharray="3,2"/>'
        f'<line x1="{x1}" y1="{y1-offset+5}" x2="{x2}" y2="{y1-offset+5}" stroke="{PALETTE["dim"]}" stroke-width="1.5" marker-start="url(#arr)" marker-end="url(#arr)"/>'
        f'<text x="{mx}" y="{y1-offset-2}" text-anchor="middle" font-size="9.5" fill="{PALETTE["dim"]}">{label}</text>'
    )


def _dim_line_v(x1, y1, y2, label, offset=30) -> str:
    """Vertical dimension line left of x1."""
    my = (y1 + y2) / 2
    return (
        f'<line x1="{x1}" y1="{y1}" x2="{x1-offset+5}" y2="{y1}" stroke="{PALETTE["dim"]}" stroke-width="1" stroke-dasharray="3,2"/>'
        f'<line x1="{x1}" y1="{y2}" x2="{x1-offset+5}" y2="{y2}" stroke="{PALETTE["dim"]}" stroke-width="1" stroke-dasharray="3,2"/>'
        f'<line x1="{x1-offset+5}" y1="{y1}" x2="{x1-offset+5}" y2="{y2}" stroke="{PALETTE["dim"]}" stroke-width="1.5" marker-start="url(#arr)" marker-end="url(#arr)"/>'
        f'<text x="{x1-offset-4}" y="{my}" text-anchor="middle" font-size="9.5" fill="{PALETTE["dim"]}" '
        f'transform="rotate(-90,{x1-offset-4},{my})">{label}</text>'
    )


# ── Door symbol ────────────────────────────────────────────────────────────────

def _door_svg(room: PlacedRoom, ox: float, oy: float) -> str:
    """Generate a door symbol (gap in wall + quarter-circle arc)."""
    if not room.door_wall:
        return ''
    poly = room.polygon
    b = bbox(poly)
    minx, miny, maxx, maxy = b
    d = _s(DOOR_FT)
    parts = []

    def px(v): return ox + _s(v)
    def py(v): return oy + _s(v)

    cx = (minx + maxx) / 2
    cy = (miny + maxy) / 2

    side = room.door_wall
    if side == 's':  # bottom wall, door opens inward (upward arc)
        bx = px(cx - DOOR_FT/2)
        by = py(maxy)
        parts += [
            f'<rect x="{bx}" y="{by - WALL_INNER/2}" width="{d}" height="{WALL_INNER+1}" fill="{PALETTE["room_bg"]}"/>',
            f'<path d="M{bx} {by} a{d} {d} 0 0 1 {d} {-d}" fill="none" stroke="{PALETTE["door_arc"]}" stroke-width="1.2" stroke-dasharray="3,2"/>',
            f'<line x1="{bx}" y1="{by}" x2="{bx}" y2="{by - d}" stroke="{PALETTE["door_arc"]}" stroke-width="1.5"/>',
            f'<text x="{bx + d/2}" y="{by - d - 3}" text-anchor="middle" font-size="8" fill="{PALETTE["label"]}" font-weight="bold">D</text>',
        ]
    elif side == 'n':  # top wall
        bx = px(cx - DOOR_FT/2)
        by = py(miny)
        parts += [
            f'<rect x="{bx}" y="{by - WALL_INNER/2}" width="{d}" height="{WALL_INNER+1}" fill="{PALETTE["room_bg"]}"/>',
            f'<path d="M{bx} {by} a{d} {d} 0 0 0 {d} {d}" fill="none" stroke="{PALETTE["door_arc"]}" stroke-width="1.2" stroke-dasharray="3,2"/>',
            f'<line x1="{bx}" y1="{by}" x2="{bx}" y2="{by + d}" stroke="{PALETTE["door_arc"]}" stroke-width="1.5"/>',
            f'<text x="{bx + d/2}" y="{by + d + 10}" text-anchor="middle" font-size="8" fill="{PALETTE["label"]}" font-weight="bold">D</text>',
        ]
    elif side == 'e':  # right wall
        bx = px(maxx)
        by = py(cy - DOOR_FT/2)
        parts += [
            f'<rect x="{bx - WALL_INNER/2}" y="{by}" width="{WALL_INNER+1}" height="{d}" fill="{PALETTE["room_bg"]}"/>',
            f'<path d="M{bx} {by} a{d} {d} 0 0 0 {-d} {d}" fill="none" stroke="{PALETTE["door_arc"]}" stroke-width="1.2" stroke-dasharray="3,2"/>',
            f'<line x1="{bx}" y1="{by}" x2="{bx - d}" y2="{by}" stroke="{PALETTE["door_arc"]}" stroke-width="1.5"/>',
        ]
    elif side == 'w':  # left wall
        bx = px(minx)
        by = py(cy - DOOR_FT/2)
        parts += [
            f'<rect x="{bx - WALL_INNER/2}" y="{by}" width="{WALL_INNER+1}" height="{d}" fill="{PALETTE["room_bg"]}"/>',
            f'<path d="M{bx} {by} a{d} {d} 0 0 1 {d} {d}" fill="none" stroke="{PALETTE["door_arc"]}" stroke-width="1.2" stroke-dasharray="3,2"/>',
            f'<line x1="{bx}" y1="{by}" x2="{bx + d}" y2="{by}" stroke="{PALETTE["door_arc"]}" stroke-width="1.5"/>',
        ]

    return '\n'.join(parts)


# ── Window symbol ──────────────────────────────────────────────────────────────

def _window_svg(room: PlacedRoom, ox: float, oy: float) -> str:
    if not room.windows:
        return ''
    poly = room.polygon
    b = bbox(poly)
    minx, miny, maxx, maxy = b
    w = _s(WIN_FT)
    thick = 5
    parts = []

    def px(v): return ox + _s(v)
    def py(v): return oy + _s(v)

    for side in room.windows:
        if side == 'n':
            cx = (px(minx) + px(maxx)) / 2
            y0 = py(miny)
            parts += [
                f'<rect x="{cx - w/2}" y="{y0 - thick/2}" width="{w}" height="{thick}" fill="{PALETTE["window"]}" stroke="{PALETTE["wall"]}" stroke-width="1"/>',
                f'<line x1="{cx - w/2}" y1="{y0}" x2="{cx + w/2}" y2="{y0}" stroke="white" stroke-width="1.5"/>',
            ]
        elif side == 's':
            cx = (px(minx) + px(maxx)) / 2
            y0 = py(maxy)
            parts += [
                f'<rect x="{cx - w/2}" y="{y0 - thick/2}" width="{w}" height="{thick}" fill="{PALETTE["window"]}" stroke="{PALETTE["wall"]}" stroke-width="1"/>',
                f'<line x1="{cx - w/2}" y1="{y0}" x2="{cx + w/2}" y2="{y0}" stroke="white" stroke-width="1.5"/>',
            ]
        elif side == 'w':
            cy = (py(miny) + py(maxy)) / 2
            x0 = px(minx)
            parts += [
                f'<rect x="{x0 - thick/2}" y="{cy - w/2}" width="{thick}" height="{w}" fill="{PALETTE["window"]}" stroke="{PALETTE["wall"]}" stroke-width="1"/>',
                f'<line x1="{x0}" y1="{cy - w/2}" x2="{x0}" y2="{cy + w/2}" stroke="white" stroke-width="1.5"/>',
            ]
        elif side == 'e':
            cy = (py(miny) + py(maxy)) / 2
            x0 = px(maxx)
            parts += [
                f'<rect x="{x0 - thick/2}" y="{cy - w/2}" width="{thick}" height="{w}" fill="{PALETTE["window"]}" stroke="{PALETTE["wall"]}" stroke-width="1"/>',
                f'<line x1="{x0}" y1="{cy - w/2}" x2="{x0}" y2="{cy + w/2}" stroke="white" stroke-width="1.5"/>',
            ]

    return '\n'.join(parts)


# ── Staircase ──────────────────────────────────────────────────────────────────

def _stair_svg(room: PlacedRoom, ox: float, oy: float) -> str:
    poly = room.polygon
    b = bbox(poly)
    minx, miny, maxx, maxy = b
    rx, ry = ox + _s(minx), oy + _s(miny)
    rw, rh = _s(maxx - minx), _s(maxy - miny)

    parts = [
        f'<rect x="{rx}" y="{ry}" width="{rw}" height="{rh}" fill="{PALETTE["stair_bg"]}" stroke="{PALETTE["wall"]}" stroke-width="{WALL_INNER}"/>'
    ]
    # Horizontal step lines
    for i in range(1, STAIR_STEPS):
        yy = ry + i * rh / STAIR_STEPS
        parts.append(f'<line x1="{rx}" y1="{yy:.1f}" x2="{rx+rw}" y2="{yy:.1f}" stroke="{PALETTE["wall_lite"]}" stroke-width="0.8"/>')

    # Arrow indicating up direction
    ax, ay = rx + rw / 2, ry + rh * 0.8
    parts.append(f'<line x1="{ax}" y1="{ay}" x2="{ax}" y2="{ry + rh*0.2}" stroke="{PALETTE["wall"]}" stroke-width="1.5" marker-end="url(#arr)"/>')
    parts.append(f'<text x="{rx + rw/2}" y="{ry + rh/2 + 4}" text-anchor="middle" font-size="9" font-weight="bold" fill="{PALETTE["label"]}">STAIR</text>')

    return '\n'.join(parts)


# ── Room label ─────────────────────────────────────────────────────────────────

def _label_svg(room: PlacedRoom, ox: float, oy: float) -> str:
    if room.is_stair:
        return ''
    poly = room.polygon
    cx, cy = centroid(poly)
    scx = ox + _s(cx)
    scy = oy + _s(cy)
    b = bbox(poly)
    room_w = b[2] - b[0]
    room_h = b[3] - b[1]

    lines = room.name.split('\n')
    n = len(lines)
    dy0 = -(n - 1) * 7

    parts = []
    for i, line in enumerate(lines):
        parts.append(
            f'<text x="{scx:.1f}" y="{scy + dy0 + i*14:.1f}" '
            f'text-anchor="middle" dominant-baseline="middle" '
            f'font-size="12" font-weight="bold" fill="{PALETTE["label"]}">{line}</text>'
        )
    # Size sub-label
    size = f"{_fmt(room_w)} × {_fmt(room_h)}"
    parts.append(
        f'<text x="{scx:.1f}" y="{scy + dy0 + n*14:.1f}" '
        f'text-anchor="middle" font-size="8.5" fill="{PALETTE["sublabel"]}">{size}</text>'
    )
    return '\n'.join(parts)


# ── Compass rose ───────────────────────────────────────────────────────────────

def _compass(cx: float, cy: float, r: float = 18) -> str:
    c = PALETTE['compass']
    return (
        f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="white" stroke="{c}" stroke-width="1.5"/>'
        f'<line x1="{cx}" y1="{cy-r+3}" x2="{cx}" y2="{cy+r-3}" stroke="{c}" stroke-width="1"/>'
        f'<line x1="{cx-r+3}" y1="{cy}" x2="{cx+r-3}" y2="{cy}" stroke="{c}" stroke-width="1"/>'
        f'<polygon points="{cx},{cy-r+2} {cx-5},{cy} {cx+5},{cy}" fill="{c}"/>'
        f'<text x="{cx}" y="{cy-r-4}" text-anchor="middle" font-size="10" font-weight="bold" fill="{c}">N</text>'
    )


# ── Main render function ───────────────────────────────────────────────────────

def render_floor(
    rooms: List[PlacedRoom],
    footprint: Polygon,
    floor: int,
    total_floors: int,
    title: str = '',
    show_compass: bool = True,
) -> str:
    """Render one floor to an SVG string."""

    b = bbox(footprint)
    plot_w = b[2] - b[0]
    plot_h = b[3] - b[1]

    svg_w = _s(plot_w) + MARGIN * 2
    svg_h = _s(plot_h) + MARGIN * 2 + 40  # +40 for title

    ox = MARGIN - _s(b[0])   # account for non-zero origin
    oy = MARGIN - _s(b[1])

    floor_label = {0: 'Ground Floor', 1: 'First Floor', 2: 'Second Floor',
                   3: 'Third Floor'}.get(floor, f'Floor {floor}')
    full_title = f"{title}  —  {floor_label}" if title else floor_label

    parts = [
        f'<svg width="{svg_w:.0f}" height="{svg_h:.0f}" xmlns="http://www.w3.org/2000/svg" '
        f'font-family="Arial, Helvetica, sans-serif">',
        '<defs>',
        _arrow_marker(),
        f'<filter id="shad"><feDropShadow dx="1" dy="1" stdDeviation="2" flood-opacity="0.12"/></filter>',
        '</defs>',
        # Background
        f'<rect width="{svg_w:.0f}" height="{svg_h:.0f}" fill="{PALETTE["bg"]}"/>',
    ]

    # ── Draw room fills first ────────────────────────────────────────────
    for room in rooms:
        if room.is_stair:
            continue
        path = _poly_to_svg_path(room.polygon, ox, oy)
        parts.append(f'<path d="{path}" fill="{PALETTE["room_bg"]}" filter="url(#shad)"/>')

    # ── Outer footprint wall ─────────────────────────────────────────────
    outer_path = _poly_to_svg_path(footprint, ox, oy)
    parts.append(f'<path d="{outer_path}" fill="none" stroke="{PALETTE["wall"]}" stroke-width="{WALL_OUTER}" stroke-linejoin="round"/>')

    # ── Inner room walls ─────────────────────────────────────────────────
    for room in rooms:
        if room.is_stair:
            continue
        path = _poly_to_svg_path(room.polygon, ox, oy)
        parts.append(f'<path d="{path}" fill="none" stroke="{PALETTE["wall"]}" stroke-width="{WALL_INNER}" stroke-linejoin="round"/>')

    # ── Staircases ────────────────────────────────────────────────────────
    for room in rooms:
        if room.is_stair:
            parts.append(_stair_svg(room, ox, oy))

    # ── Windows ───────────────────────────────────────────────────────────
    for room in rooms:
        parts.append(_window_svg(room, ox, oy))

    # ── Doors ─────────────────────────────────────────────────────────────
    for room in rooms:
        if not room.is_stair:
            parts.append(_door_svg(room, ox, oy))

    # ── Labels ────────────────────────────────────────────────────────────
    for room in rooms:
        parts.append(_label_svg(room, ox, oy))

    # ── Dimension lines (overall bounding box) ────────────────────────────
    px0 = ox + _s(b[0])
    py0 = oy + _s(b[1])
    px1 = ox + _s(b[2])
    py1 = oy + _s(b[3])

    parts.append(_dim_line_h(px0, py0, px1, _fmt(plot_w), offset=30))
    parts.append(_dim_line_v(px0, py0, py1, _fmt(plot_h), offset=35))

    # ── Compass ───────────────────────────────────────────────────────────
    if show_compass:
        parts.append(_compass(svg_w - 30, oy + 30))

    # ── Title ─────────────────────────────────────────────────────────────
    parts.append(
        f'<text x="{svg_w/2:.0f}" y="{svg_h - 12}" text-anchor="middle" '
        f'font-size="14" font-weight="bold" fill="{PALETTE["title"]}">{full_title}</text>'
    )

    parts.append('</svg>')
    return '\n'.join(parts)


def render_all_floors(
    floor_data: Dict[int, List[PlacedRoom]],
    footprint: Polygon,
    title: str = '',
) -> Dict[int, str]:
    """Return {floor_number: svg_string} for all floors."""
    total = len(floor_data)
    return {
        fl: render_floor(rooms, footprint, fl, total, title)
        for fl, rooms in floor_data.items()
    }
