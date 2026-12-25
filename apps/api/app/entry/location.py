"""Is a point inside India? (LOC-02). Boundary: Natural Earth 1:10m, India point of view."""

import json
from functools import cache
from pathlib import Path

# shortcut: about 5 km of slack for coarse borders and coasts. Use a survey-grade
# boundary service before relying on this near a land border.
MARGIN = 0.05

Ring = list[tuple[float, float]]


@cache
def _rings() -> list[Ring]:
    rings: list[Ring] = json.loads(
        (Path(__file__).parent / "india_boundary.json").read_text("utf-8")
    )
    return rings


def _near(x: float, y: float, a: tuple[float, float], b: tuple[float, float]) -> bool:
    (x1, y1), (x2, y2) = a, b
    dx, dy = x2 - x1, y2 - y1
    span = dx * dx + dy * dy
    t = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / span)) if span else 0.0
    return (x - x1 - t * dx) ** 2 + (y - y1 - t * dy) ** 2 <= MARGIN**2


def in_india(lat: float, lng: float) -> bool:
    for ring in _rings():
        inside = False
        for a, b in zip(ring, ring[1:] + ring[:1], strict=True):
            if _near(lng, lat, a, b):
                return True
            if (a[1] > lat) != (b[1] > lat) and lng < (b[0] - a[0]) * (lat - a[1]) / (
                b[1] - a[1]
            ) + a[0]:
                inside = not inside
        if inside:
            return True
    return False
