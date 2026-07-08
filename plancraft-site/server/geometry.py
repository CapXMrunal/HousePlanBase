"""
geometry.py — Polygon utilities for floor plan layout.

All coordinates are in feet. Origin is top-left.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import List, Tuple, Optional
import math

from shapely.geometry import Polygon, MultiPolygon, LineString, Point
from shapely.ops import split, unary_union
from shapely.affinity import translate, rotate
import shapely


# ── Types ──────────────────────────────────────────────────────────────────────
Pt = Tuple[float, float]   # (x, y) in feet


@dataclass
class PlacedRoom:
    """A room polygon with metadata."""
    name: str
    role: str                   # 'bedroom','bathroom','kitchen','living','dining','stair','corridor'
    polygon: Polygon
    floor: int = 0
    door_wall: Optional[str] = None   # 'n','s','e','w' — which wall has the door
    windows: List[str] = field(default_factory=list)  # wall sides with windows
    is_stair: bool = False


# ── Polygon helpers ────────────────────────────────────────────────────────────

def make_rect(x: float, y: float, w: float, h: float) -> Polygon:
    return Polygon([(x,y),(x+w,y),(x+w,y+h),(x,y+h)])


def bbox(poly: Polygon) -> Tuple[float,float,float,float]:
    """Return (minx, miny, maxx, maxy)."""
    return poly.bounds


def poly_width(poly: Polygon) -> float:
    b = bbox(poly)
    return b[2] - b[0]


def poly_height(poly: Polygon) -> float:
    b = bbox(poly)
    return b[3] - b[1]


def centroid(poly: Polygon) -> Pt:
    c = poly.centroid
    return (c.x, c.y)


def area(poly: Polygon) -> float:
    return poly.area


def slice_horizontal(poly: Polygon, y: float) -> Tuple[Optional[Polygon], Optional[Polygon]]:
    """Slice polygon with a horizontal line at y. Returns (above, below)."""
    minx, miny, maxx, maxy = bbox(poly)
    blade = LineString([(minx - 1, y), (maxx + 1, y)])
    try:
        result = split(poly, blade)
        parts = list(result.geoms) if hasattr(result, 'geoms') else [result]
        above = [p for p in parts if p.centroid.y < y]
        below = [p for p in parts if p.centroid.y >= y]
        top = unary_union(above) if above else None
        bot = unary_union(below) if below else None
        return (top, bot)
    except Exception:
        return (None, poly)


def slice_vertical(poly: Polygon, x: float) -> Tuple[Optional[Polygon], Optional[Polygon]]:
    """Slice polygon with a vertical line at x. Returns (left, right)."""
    minx, miny, maxx, maxy = bbox(poly)
    blade = LineString([(x, miny - 1), (x, maxy + 1)])
    try:
        result = split(poly, blade)
        parts = list(result.geoms) if hasattr(result, 'geoms') else [result]
        left  = [p for p in parts if p.centroid.x < x]
        right = [p for p in parts if p.centroid.x >= x]
        L = unary_union(left)  if left  else None
        R = unary_union(right) if right else None
        return (L, R)
    except Exception:
        return (poly, None)


def shrink(poly: Polygon, amount: float) -> Polygon:
    """Inward offset (shrink) a polygon by `amount` feet."""
    result = poly.buffer(-amount)
    if result.is_empty:
        return poly
    if isinstance(result, MultiPolygon):
        result = max(result.geoms, key=lambda p: p.area)
    return result


def shared_wall_side(a: Polygon, b: Polygon, tolerance: float = 0.3) -> Optional[str]:
    """
    Return which side of polygon `a` is adjacent to `b`.
    Returns 'n','s','e','w' or None.
    """
    inter = a.intersection(b)
    if inter.is_empty or inter.area > 0.01:
        return None
    # It should be a line
    cx, cy = inter.centroid.x, inter.centroid.y
    ab, at, ar, aa = bbox(a)
    if abs(cy - at) < tolerance: return 'n'
    if abs(cy - aa) < tolerance: return 's'
    if abs(cx - ab) < tolerance: return 'w'
    if abs(cx - ar) < tolerance: return 'e'
    return None


def outer_sides(poly: Polygon, boundary: Polygon, tolerance: float = 0.5) -> List[str]:
    """Return which sides of `poly` touch the outer `boundary`."""
    sides = []
    minx, miny, maxx, maxy = bbox(poly)
    bminx, bminy, bmaxx, bmaxy = bbox(boundary)
    if abs(miny - bminy) < tolerance: sides.append('n')
    if abs(maxy - bmaxy) < tolerance: sides.append('s')
    if abs(minx - bminx) < tolerance: sides.append('w')
    if abs(maxx - bmaxx) < tolerance: sides.append('e')
    return sides


def dominant_axis(poly: Polygon) -> str:
    """Return 'h' if polygon is wider than tall, else 'v'."""
    b = bbox(poly)
    return 'h' if (b[2]-b[0]) >= (b[3]-b[1]) else 'v'


def polygon_from_points(pts: List[Pt]) -> Polygon:
    return Polygon(pts)
