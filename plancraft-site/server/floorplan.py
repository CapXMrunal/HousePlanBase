"""
floorplan.py — Public API for the floor plan generator.

Usage:
    from floorplan import generate, Preferences, save_svg, save_all

    # Simple rectangle
    svgs = generate(width=25.5, height=30, floors=2, bedrooms=3)

    # Custom L-shaped polygon
    svgs = generate(
        polygon=[(0,0),(25,0),(25,15),(15,15),(15,30),(0,30)],
        floors=2, bedrooms=3, bathrooms=2,
        style='spacious',
    )

    save_all(svgs, prefix='my_home')
"""

from __future__ import annotations
from typing import List, Tuple, Optional, Dict

from shapely.geometry import Polygon

from geometry import polygon_from_points
from layout_engine import Preferences, layout
from renderer import render_all_floors


# ── Public types re-exported ───────────────────────────────────────────────────
__all__ = ['Preferences', 'generate', 'save_svg', 'save_all']


# ── Entry point ────────────────────────────────────────────────────────────────

def generate(
    # Plot shape — provide EITHER a polygon OR width+height
    polygon: Optional[List[Tuple[float, float]]] = None,
    width:   Optional[float] = None,
    height:  Optional[float] = None,

    # Programme
    floors:    int  = 1,
    bedrooms:  int  = 2,
    bathrooms: int  = 1,
    has_kitchen: bool = True,
    has_dining:  bool = True,
    has_living:  bool = True,
    has_study:   bool = False,
    has_garage:  bool = False,

    # Style
    style: str = 'spacious',   # 'compact' | 'spacious' | 'efficient'
    front_rooms:   Optional[List[str]] = None,
    private_rooms: Optional[List[str]] = None,
    area_weights:  Optional[Dict[str, float]] = None,

    # Misc
    title: str = '',
    seed:  int = 42,

    # Pass a fully-built Preferences object instead (overrides above)
    prefs: Optional[Preferences] = None,
) -> Dict[int, str]:
    """
    Generate floor plan SVGs for every floor.

    Returns
    -------
    dict  {floor_number (int): svg_string (str)}
        floor 0 = ground floor, 1 = first floor, etc.
    """
    # ── Build footprint ────────────────────────────────────────────────────────
    if polygon is not None:
        footprint = polygon_from_points(polygon)
    elif width is not None and height is not None:
        footprint = Polygon([(0,0),(width,0),(width,height),(0,height)])
    else:
        raise ValueError("Provide either 'polygon' or both 'width' and 'height'.")

    if not footprint.is_valid:
        footprint = footprint.buffer(0)

    # ── Build preferences ──────────────────────────────────────────────────────
    if prefs is None:
        _area = _style_weights(style)
        if area_weights:
            _area.update(area_weights)

        prefs = Preferences(
            bedrooms=bedrooms,
            bathrooms=min(bathrooms, bedrooms + 1),
            floors=floors,
            has_kitchen=has_kitchen,
            has_dining=has_dining,
            has_living=has_living,
            has_study=has_study,
            has_garage=has_garage,
            style=style,
            front_rooms=front_rooms  or ['living', 'dining'],
            private_rooms=private_rooms or ['bedroom', 'bathroom'],
            area_weights=_area,
            seed=seed,
        )

    # ── Run layout engine ──────────────────────────────────────────────────────
    floor_data = layout(footprint, prefs)

    # ── Render SVGs ───────────────────────────────────────────────────────────
    _title = title or _auto_title(prefs, footprint)
    return render_all_floors(floor_data, footprint, title=_title)


# ── Style presets ──────────────────────────────────────────────────────────────

def _style_weights(style: str) -> Dict[str, float]:
    base = {
        'living':   1.8,
        'dining':   1.2,
        'bedroom':  1.4,
        'bathroom': 0.6,
        'kitchen':  1.0,
        'study':    0.8,
        'garage':   1.5,
        'stair':    0.5,
        'corridor': 0.3,
    }
    if style == 'compact':
        base.update({'living': 1.2, 'bedroom': 1.1, 'bathroom': 0.5, 'kitchen': 0.8})
    elif style == 'spacious':
        base.update({'living': 2.2, 'bedroom': 1.8, 'bathroom': 0.8, 'kitchen': 1.2})
    elif style == 'efficient':
        base.update({'living': 1.4, 'bedroom': 1.3, 'bathroom': 0.55, 'kitchen': 0.9})
    return base


def _auto_title(prefs: Preferences, footprint: Polygon) -> str:
    from geometry import bbox
    b = bbox(footprint)
    w = b[2] - b[0]; h = b[3] - b[1]
    bhk = prefs.bedrooms
    fl  = prefs.floors
    fl_str = f"{fl} Floor" + ("s" if fl > 1 else "")
    return f"{bhk}-BHK · {fl_str} · {w:.0f}′ × {h:.0f}′"


# ── File utilities ─────────────────────────────────────────────────────────────

def save_svg(svg: str, path: str) -> None:
    """Save a single SVG string to a file."""
    with open(path, 'w', encoding='utf-8') as f:
        f.write(svg)
    print(f"  Saved → {path}")


def save_all(svgs: Dict[int, str], prefix: str = 'floor_plan') -> List[str]:
    """
    Save all floor SVGs.  Returns list of file paths.
    svgs : {floor_number: svg_string}
    """
    names = {0: 'ground', 1: 'first', 2: 'second', 3: 'third'}
    paths = []
    for fl, svg in sorted(svgs.items()):
        name = names.get(fl, str(fl))
        path = f"{prefix}_{name}_floor.svg"
        save_svg(svg, path)
        paths.append(path)
    return paths
