"""Small geodesy helpers: distances, polylines, chainage."""
from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from functools import lru_cache

R_EARTH = 6371000.0


def haversine(lat1, lon1, lat2, lon2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R_EARTH * math.asin(math.sqrt(a))


def bearing(lat1, lon1, lat2, lon2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def _xy(lat, lon, lat0):
    return (math.radians(lon) * R_EARTH * math.cos(math.radians(lat0)), math.radians(lat) * R_EARTH)


def cumulative(line):
    """Distance along the line at each vertex (cached: routes are reused a lot)."""
    return list(_cumulative(tuple(map(tuple, line))))


@lru_cache(maxsize=64)
def _cumulative(line):
    out = [0.0]
    for (a, b), (c, d) in zip(line[:-1], line[1:]):
        out.append(out[-1] + haversine(a, b, c, d))
    return tuple(out)


def project(line, lat, lon):
    """Project a point onto a polyline of (lat, lon).

    Returns (chainage_m, offset_m, side) where side is -1 left, +1 right
    of the direction of travel."""
    cum = cumulative(line)
    best = (float("inf"), 0.0, 0)
    px, py = _xy(lat, lon, lat)
    for i in range(len(line) - 1):
        ax, ay = _xy(*line[i], lat)
        bx, by = _xy(*line[i + 1], lat)
        dx, dy = bx - ax, by - ay
        L2 = dx * dx + dy * dy
        t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2))
        qx, qy = ax + t * dx, ay + t * dy
        dist = math.hypot(px - qx, py - qy)
        if dist < best[0]:
            cross = dx * (py - ay) - dy * (px - ax)
            best = (dist, cum[i] + t * (cum[i + 1] - cum[i]), -1 if cross > 0 else 1)
    return best[1], best[0], best[2]


def point_at(line, chainage, cum=None):
    cum = cum if cum is not None else _cumulative(tuple(map(tuple, line)))
    if chainage <= 0:
        return tuple(line[0])
    i = bisect_left(cum, chainage)
    if i >= len(cum):
        return tuple(line[-1])
    i = max(1, i)
    seg = cum[i] - cum[i - 1]
    t = 0 if seg == 0 else (chainage - cum[i - 1]) / seg
    return (line[i - 1][0] + t * (line[i][0] - line[i - 1][0]), line[i - 1][1] + t * (line[i][1] - line[i - 1][1]))


def slice_line(line, start, end):
    cum = _cumulative(tuple(map(tuple, line)))
    pts = [point_at(line, start, cum)]
    pts += [tuple(p) for p, c in zip(line, cum) if start < c < end]
    pts.append(point_at(line, end, cum))
    return pts


def slice_by_cum(line, cum, start, end, nd=6):
    """slice_line for a line whose cumulative distances are already known:
    O(log n) per slice, so thousands of stretches stay quick."""
    i0, i1 = bisect_right(cum, start), bisect_left(cum, end)
    pts = [point_at(line, start, cum)] + list(line[i0:i1]) + [point_at(line, end, cum)]
    return [[round(p[0], nd), round(p[1], nd)] for p in pts]


def resample(line, step):
    cum = _cumulative(tuple(map(tuple, line)))
    total = cum[-1]
    n = max(2, int(total // step) + 1)
    return [point_at(line, i * total / (n - 1), cum) for i in range(n)]


def circle_radius(p1, p2, p3) -> float:
    """Radius of the circle through three (lat, lon) points, in metres."""
    lat0 = p2[0]
    (x1, y1), (x2, y2), (x3, y3) = (_xy(*p, lat0) for p in (p1, p2, p3))
    a = math.hypot(x2 - x1, y2 - y1)
    b = math.hypot(x3 - x2, y3 - y2)
    c = math.hypot(x3 - x1, y3 - y1)
    area2 = abs((x2 - x1) * (y3 - y1) - (x3 - x1) * (y2 - y1))
    if area2 < 1e-6:
        return float("inf")
    return a * b * c / (2 * area2)
