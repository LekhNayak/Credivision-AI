"""Rebuild app/entry/india_boundary.json from Natural Earth (public domain).

Usage: python scripts/build_india_boundary.py <ne_10m_admin_0_countries_ind.geojson>
Points closer than TOLERANCE to a straight line are dropped. The check adds a wider margin.
"""

import json
import sys
from pathlib import Path

TOLERANCE = 0.02  # degrees, about 2 km
Point = tuple[float, float]


def simplify(points: list[Point]) -> list[Point]:
    """Douglas-Peucker without recursion."""
    keep = {0, len(points) - 1}
    stack = [(0, len(points) - 1)]
    while stack:
        start, end = stack.pop()
        (x1, y1), (x2, y2) = points[start], points[end]
        length = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
        worst, index = 0.0, 0
        for i in range(start + 1, end):
            x, y = points[i]
            distance = (
                abs((x2 - x1) * (y1 - y) - (x1 - x) * (y2 - y1)) / length
                if length
                else ((x - x1) ** 2 + (y - y1) ** 2) ** 0.5
            )
            if distance > worst:
                worst, index = distance, i
        if worst > TOLERANCE:
            keep.add(index)
            stack += [(start, index), (index, end)]
    return [points[i] for i in sorted(keep)]


def main() -> None:
    data = json.loads(Path(sys.argv[1]).read_text("utf-8"))
    india = next(f for f in data["features"] if f["properties"]["ADM0_A3"] == "IND")
    rings = [
        [(round(x, 3), round(y, 3)) for x, y in simplify([(p[0], p[1]) for p in polygon[0]])]
        for polygon in india["geometry"]["coordinates"]
    ]
    out = Path(__file__).parents[1] / "apps/api/app/entry/india_boundary.json"
    out.write_text(json.dumps([r for r in rings if len(r) > 3], separators=(",", ":")), "utf-8")
    print(len(rings), "rings,", sum(map(len, rings)), "points,", out.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
