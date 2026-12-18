"""SVG preview of an environment's real geometry (ATH-503): walls, openings, obstacles, rooms.

Entities (ground truth people and hazards) are never drawn in a preview.
"""
from __future__ import annotations

from html import escape

from mapping.model import Environment


def svg_preview(env: Environment, width_px: int = 240) -> str:
    min_x, min_y, max_x, max_y = env.bounds
    w, h = max_x - min_x, max_y - min_y
    scale = width_px / w
    height_px = max(1, round(h * scale))
    X = lambda x: round((x - min_x) * scale, 1)
    Y = lambda y: round((max_y - y) * scale, 1)  # SVG y grows downwards
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width_px} {height_px}" '
             f'width="{width_px}" height="{height_px}" role="img" aria-label="{escape(env.name)}">',
             f'<rect width="{width_px}" height="{height_px}" fill="#0c1724"/>']
    if env.outline:
        pts = " ".join(f"{X(x)},{Y(y)}" for x, y in env.outline)
        parts.append(f'<polygon points="{pts}" fill="#13233a" stroke="#c9d6e6" stroke-width="1.5"/>')
    for r in env.rooms:
        pts = " ".join(f"{X(x)},{Y(y)}" for x, y in r.polygon)
        parts.append(f'<polygon points="{pts}" fill="#13233a" stroke="none"/>')
    for o in env.obstacles:
        pts = " ".join(f"{X(x)},{Y(y)}" for x, y in o.polygon)
        parts.append(f'<polygon points="{pts}" fill="#3a4a60"/>')
    for wl in env.walls:
        if wl.polygon:
            pts = " ".join(f"{X(x)},{Y(y)}" for x, y in wl.polygon)
            parts.append(f'<polygon points="{pts}" fill="#c9d6e6"/>')
            continue
        stroke = max(1.0, (wl.thickness["value"] or 0.1) * scale)
        parts.append(f'<line x1="{X(wl.a[0])}" y1="{Y(wl.a[1])}" x2="{X(wl.b[0])}" y2="{Y(wl.b[1])}" '
                     f'stroke="#c9d6e6" stroke-width="{stroke:.1f}"/>')
    for o in env.openings:
        parts.append(f'<line x1="{X(o.a[0])}" y1="{Y(o.a[1])}" x2="{X(o.b[0])}" y2="{Y(o.b[1])}" '
                     f'stroke="#13233a" stroke-width="{max(2.0, 0.3 * scale):.1f}"/>')
    parts.append("</svg>")
    return "".join(parts)
