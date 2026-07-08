"""
layout_engine.py — Preference-driven, polygon-aware floor plan layout.

No hard-coded room dimensions. Everything flows from a Preferences object
and the shape of the plot polygon.

Algorithm (per floor):
  1. Slice the floor polygon into a grid of strips based on room count.
  2. Assign roles (bedroom, bathroom, kitchen…) using preference weights.
  3. Determine door/window sides from adjacency and outer-wall analysis.
  4. Stack floors vertically (staircases connect them).
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import List, Tuple, Dict, Optional
import math, random

from shapely.geometry import Polygon, MultiPolygon
from shapely.ops import unary_union

from geometry import (
    PlacedRoom, Pt, bbox, area, poly_width, poly_height, centroid,
    slice_horizontal, slice_vertical, shrink, outer_sides,
    dominant_axis, make_rect, polygon_from_points
)


# ── Preference model ───────────────────────────────────────────────────────────

@dataclass
class Preferences:
    """
    High-level user preferences. No explicit room sizes required.
    The layout engine derives everything from these.
    """
    # ── Programme ──────────────────────────────────────────────────────────────
    bedrooms: int   = 2      # number of bedrooms
    bathrooms: int  = 1      # number of bathrooms (auto-clipped to bedrooms+1)
    floors: int     = 1      # number of floors (ground = 0)
    has_kitchen: bool = True
    has_dining: bool  = True
    has_living: bool  = True
    has_study: bool   = False
    has_garage: bool  = False

    # ── Style / priorities ─────────────────────────────────────────────────────
    # 'compact' | 'spacious' | 'efficient'
    style: str = 'spacious'

    # Rooms that should face the front (south wall for standard orientation)
    front_rooms: List[str] = field(default_factory=lambda: ['living'])

    # Rooms that should face the back / be private
    private_rooms: List[str] = field(default_factory=lambda: ['bedroom','bathroom'])

    # Rooms that need exterior windows
    window_rooms: List[str] = field(default_factory=lambda:
        ['bedroom','living','dining','study','kitchen'])

    # Relative area weights (will be normalised)
    area_weights: Dict[str, float] = field(default_factory=lambda: {
        'living':   1.8,
        'dining':   1.2,
        'bedroom':  1.4,
        'bathroom': 0.6,
        'kitchen':  1.0,
        'study':    0.8,
        'garage':   1.5,
        'stair':    0.5,
        'corridor': 0.3,
    })

    # Adjacency preferences: rooms that should share a wall
    prefer_adjacent: List[Tuple[str,str]] = field(default_factory=lambda: [
        ('kitchen','dining'),
        ('dining','living'),
        ('bedroom','bathroom'),
    ])

    seed: int = 42   # for reproducible layouts


# ── Room programme builder ────────────────────────────────────────────────────

def build_programme(prefs: Preferences) -> List[Tuple[str,str]]:
    """
    Return ordered list of (role, display_name) for ONE floor.
    Ground floor gets living/kitchen/dining; upper floors get bedrooms/bathrooms.
    We build per-floor separately in layout().
    """
    pass   # see _programme_for_floor below


def _programme_for_floor(prefs: Preferences, floor: int,
                          total_floors: int) -> List[Tuple[str,str]]:
    """Return list of (role, label) for this floor."""
    rooms: List[Tuple[str,str]] = []

    if total_floors == 1:
        # Everything on one floor
        if prefs.has_living:   rooms.append(('living',  'LIVING\nAREA'))
        if prefs.has_dining:   rooms.append(('dining',  'DINING'))
        if prefs.has_kitchen:  rooms.append(('kitchen', 'KITCHEN'))
        for i in range(prefs.bedrooms):
            rooms.append(('bedroom', f'BED\nROOM {i+1}' if prefs.bedrooms > 1 else 'BED\nROOM'))
        for i in range(min(prefs.bathrooms, prefs.bedrooms + 1)):
            rooms.append(('bathroom', 'BATH\nW/C'))
        if prefs.has_study:    rooms.append(('study',   'STUDY'))
        if prefs.has_garage:   rooms.append(('garage',  'GARAGE'))

    elif floor == 0:
        # Ground floor — public spaces
        if prefs.has_living:   rooms.append(('living',  'LIVING\nAREA'))
        if prefs.has_dining:   rooms.append(('dining',  'DINING'))
        if prefs.has_kitchen:  rooms.append(('kitchen', 'KITCHEN'))
        if prefs.has_garage:   rooms.append(('garage',  'GARAGE'))
        # ½ bathrooms on ground if more than 1
        guest_baths = max(0, prefs.bathrooms - prefs.bedrooms)
        for i in range(guest_baths):
            rooms.append(('bathroom', 'GUEST\nBATH'))
        rooms.append(('stair',   'STAIR'))

    else:
        # Upper floors — private spaces
        beds_per_floor = math.ceil(prefs.bedrooms / (total_floors - 1))
        baths_per_floor = math.ceil(min(prefs.bathrooms, prefs.bedrooms) / (total_floors - 1))
        floor_idx = floor - 1

        start_bed = floor_idx * beds_per_floor
        end_bed   = min(prefs.bedrooms, start_bed + beds_per_floor)
        for i in range(start_bed, end_bed):
            rooms.append(('bedroom', f'BED\nROOM {i+1}'))

        start_bath = floor_idx * baths_per_floor
        end_bath   = min(prefs.bathrooms, start_bath + baths_per_floor)
        for i in range(start_bath, end_bath):
            rooms.append(('bathroom', 'BATH\nW/C'))

        if prefs.has_study and floor == 1:
            rooms.append(('study', 'STUDY'))

        if total_floors > 2 or floor == total_floors - 1:
            rooms.append(('stair', 'STAIR'))

    return rooms


# ── Core slicer ───────────────────────────────────────────────────────────────

def _weighted_slices(poly: Polygon, weights: List[float],
                     axis: str) -> List[Polygon]:
    """
    Slice `poly` into len(weights) strips along `axis` ('h'=horizontal rows,
    'v'=vertical columns) proportional to weights. Returns list of sub-polygons.
    """
    total = sum(weights)
    fractions = [w / total for w in weights]
    b = bbox(poly)
    span = (b[3] - b[1]) if axis == 'h' else (b[2] - b[0])
    origin = b[1] if axis == 'h' else b[0]

    slices = []
    remaining = poly
    cumulative = 0.0

    for i, frac in enumerate(fractions[:-1]):
        cumulative += frac
        cut = origin + cumulative * span
        if axis == 'h':
            top, remaining = slice_horizontal(remaining, cut)
            if top is not None and not top.is_empty:
                slices.append(top)
        else:
            left, remaining = slice_vertical(remaining, cut)
            if left is not None and not left.is_empty:
                slices.append(left)

    if remaining is not None and not remaining.is_empty:
        slices.append(remaining)

    return slices


def _assign_roles(slices: List[Polygon],
                  programme: List[Tuple[str, str]],
                  prefs: Preferences,
                  boundary: Polygon,
                  floor: int) -> List[PlacedRoom]:
    """
    Match slices to programme entries using preference heuristics:
      - Front rooms → southernmost slices
      - Private rooms → northernmost slices
      - Bathrooms/kitchens → interior (no exterior wall preferred)
    """
    rng = random.Random(prefs.seed + floor * 31)

    # Score each (slice_idx, role) pair
    # Lower score = better match
    n = min(len(slices), len(programme))
    slices = slices[:n]
    programme = programme[:n]

    # Build a cost matrix
    costs = [[0.0] * len(slices) for _ in range(len(programme))]
    b = bbox(boundary)
    south_y = b[3]
    north_y = b[1]

    for pi, (role, label) in enumerate(programme):
        for si, sl in enumerate(slices):
            cx, cy = centroid(sl)
            outers = outer_sides(sl, boundary)
            has_exterior = len(outers) > 0
            is_south = abs(cy - south_y) < poly_height(boundary) * 0.35
            is_north = abs(cy - north_y) < poly_height(boundary) * 0.35

            cost = 0.0

            # Front rooms should be south
            if role in prefs.front_rooms:
                cost += 0 if is_south else 20

            # Private rooms should be north or interior
            if role in prefs.private_rooms:
                cost += 0 if is_north else 10

            # Bathrooms/kitchens: prefer interior (no exterior wall), or at least not south
            if role in ('bathroom', 'kitchen'):
                cost += 0 if not has_exterior else 5
                cost += 10 if is_south else 0

            # Bedrooms want exterior (for windows)
            if role == 'bedroom':
                cost += 0 if has_exterior else 8

            # Living wants south/exterior
            if role == 'living':
                cost += 0 if (is_south and has_exterior) else 6

            # Stairs: prefer corner / interior
            if role == 'stair':
                cost += 0 if not is_south else 5

            costs[pi][si] = cost + rng.uniform(0, 0.5)  # small noise

    # Greedy assignment: pick best match
    assigned = {}   # slice_idx -> programme_idx
    used_slices = set()
    used_programme = set()

    # Sort programme entries by how strongly they care about placement
    order = sorted(range(len(programme)),
                   key=lambda pi: -max(costs[pi][si] for si in range(len(slices))))

    for pi in order:
        if pi in used_programme: continue
        best_si = min(
            (si for si in range(len(slices)) if si not in used_slices),
            key=lambda si: costs[pi][si],
            default=None
        )
        if best_si is not None:
            assigned[best_si] = pi
            used_slices.add(best_si)
            used_programme.add(pi)

    # Build PlacedRoom objects
    placed = []
    for si, sl in enumerate(slices):
        pi = assigned.get(si)
        if pi is None:
            continue
        role, label = programme[pi]
        outers = outer_sides(sl, boundary)

        # Door side: prefer interior wall (not outer boundary)
        all_sides = ['n','s','e','w']
        interior_sides = [s for s in all_sides if s not in outers]
        door_wall = interior_sides[0] if interior_sides else (outers[0] if outers else 's')

        # Windows: exterior walls, for rooms that want them
        windows = outers if role in prefs.window_rooms else []

        placed.append(PlacedRoom(
            name=label, role=role, polygon=sl,
            floor=floor,
            door_wall=door_wall,
            windows=windows,
            is_stair=(role == 'stair'),
        ))

    return placed


# ── Subdivision: split wide strips into multiple rooms ────────────────────────

def _subdivide_strip(strip: Polygon, count: int,
                     weights: List[float]) -> List[Polygon]:
    """Further subdivide a strip into `count` sub-rooms."""
    axis = 'v' if dominant_axis(strip) == 'h' else 'h'
    return _weighted_slices(strip, weights[:count] or [1]*count, axis)


# ── Per-floor layout ──────────────────────────────────────────────────────────

def layout_floor(floor_polygon: Polygon,
                 prefs: Preferences,
                 floor: int,
                 total_floors: int) -> List[PlacedRoom]:
    """
    Generate room placements for one floor.
    """
    programme = _programme_for_floor(prefs, floor, total_floors)
    if not programme:
        return []

    n = len(programme)
    # Get area weights for each programme entry
    weights = [prefs.area_weights.get(role, 1.0) for role, _ in programme]

    # Choose primary slicing axis based on plot shape
    axis = dominant_axis(floor_polygon)
    # For ground floor of multi-storey, prefer horizontal bands (public at front/bottom)
    if total_floors > 1 and floor == 0:
        axis = 'h'

    # First pass: slice into n strips
    primary_slices = _weighted_slices(floor_polygon, weights, axis)

    # Ensure we have at least n slices (pad with last if short)
    while len(primary_slices) < n:
        primary_slices.append(primary_slices[-1] if primary_slices else floor_polygon)

    # Assign roles
    placed = _assign_roles(primary_slices, programme, prefs, floor_polygon, floor)
    return placed


# ── Multi-floor layout entry point ────────────────────────────────────────────

def layout(footprint: Polygon,
           prefs: Preferences) -> Dict[int, List[PlacedRoom]]:
    """
    Main entry point. Returns dict {floor_number: [PlacedRoom, ...]}.

    footprint : the ground-floor polygon (arbitrary shape) in feet.
    prefs     : user preferences.
    """
    result: Dict[int, List[PlacedRoom]] = {}

    for floor in range(prefs.floors):
        # For upper floors, use same footprint (stacked building)
        rooms = layout_floor(footprint, prefs, floor, prefs.floors)
        result[floor] = rooms

    # Post-process: ensure staircase rooms line up across floors
    _align_stairs(result, prefs)

    return result


def _align_stairs(floors: Dict[int, List[PlacedRoom]], prefs: Preferences):
    """Make stair rooms on each floor occupy the same polygon."""
    if prefs.floors < 2:
        return

    ground_stairs = [r for r in floors.get(0, []) if r.is_stair]
    if not ground_stairs:
        return

    stair_poly = ground_stairs[0].polygon

    for fl in range(1, prefs.floors):
        existing = [r for r in floors.get(fl, []) if r.is_stair]
        if existing:
            existing[0].polygon = stair_poly
        else:
            floors[fl].append(PlacedRoom(
                name='STAIR', role='stair',
                polygon=stair_poly, floor=fl,
                is_stair=True,
            ))
