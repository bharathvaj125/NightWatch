"""Safe speed for every stretch (feature 4).

For each 200 m stretch, the safe speed is the lowest of:
  - the speed you can stop from within the night seeing distance of what is
    really there (dark stopped vehicles, unlit obstructions),
  - the speed from which you can slow for a hump you can see,
  - the curve design speed,
  - a surface cap for rough or potholed road.
The one that sets it is the binding hazard; fixing it is what raises the
safe speed.
"""
from __future__ import annotations

import numpy as np

from .. import config, geo
from . import physics
from .limits import legal_limit

ACTIVE = {"open", "confirmed", "assigned", "fix_reported", "reopened"}
DAY_SEEING_M = 400.0  # ASSUMPTION: daylight sight distance to a stopped truck


def _constraint(h, night, wet, glare, lit):
    kind = h["kind"]
    a = h.get("attrs") or {}
    side = a.get("side", "left")
    if kind in ("dark_vehicle", "obstruction"):
        if not night:
            seen = DAY_SEEING_M
        elif a.get("seeing_m"):
            seen = float(a["seeing_m"]) * (config.GLARE_FACTOR if glare else 1.0)
        else:
            seen = physics.seeing_distance(a.get("conspicuity"), glare=glare, lit=lit)
        v = physics.speed_to_stop_within(seen, wet=wet)
        what = "Dark heavy vehicle stopped" if kind == "dark_vehicle" else "Obstruction"
        return v, f"{what} on the {side}, seen from about {seen:.0f} m{' at night' if night else ''}: " \
                  f"stop-in-time speed {v:.0f} km/h."
    if kind == "hump":
        visible = a.get("marked") and (a.get("night_visible", True) or not night)
        seen = config.HUMP_SEEN_MARKED_M if visible else config.HUMP_SEEN_UNMARKED_M
        if not night and not visible:
            seen = 60.0  # ASSUMPTION: unmarked hump seen by day
        v = physics.speed_to_slow_within(seen, config.HUMP_CROSSING_KMH)
        label = "Marked hump" if visible else ("Hump, marking not yet checked" if a.get("marked") is None else "Unmarked hump")
        return v, f"{label}, seen from about {seen:.0f} m: slow-down speed {v:.0f} km/h."
    if kind == "pothole":
        v = config.SURFACE_CAP_KMH["potholed"]
        return v, f"Pothole reported: {v:.0f} km/h cap."
    if kind == "surface":
        cls = a.get("class", "smooth")
        cap = config.SURFACE_CAP_KMH.get(cls)
        if cap is None:
            return None
        return cap, f"{cls.capitalize()} surface: {cap:.0f} km/h cap."
    return None


def _curvature_by_stretch(line, edges):
    """Smallest curve radius in each stretch, from a smoothed centreline.

    Map polylines have kinks at vertices and junctions; smoothing over
    +-75 m and fitting circles through points 75 m apart keeps only real
    curves. Radii under 30 m are junction artefacts and are ignored."""
    pts = geo.resample(line, 25.0)
    if len(pts) < 9:
        return [float("inf")] * (len(edges) - 1)
    arr = np.array(pts)
    k = 7
    pad = np.pad(arr, ((k // 2, k // 2), (0, 0)), mode="edge")
    sm = np.stack([np.convolve(pad[:, j], np.ones(k) / k, mode="valid") for j in range(2)], axis=1)
    # Vectorised over the whole line (same maths as geo.cumulative and geo.circle_radius).
    lat, lon = np.radians(sm[:, 0]), np.radians(sm[:, 1])
    R = geo.R_EARTH
    h = np.sin(np.diff(lat) / 2) ** 2 + np.cos(lat[:-1]) * np.cos(lat[1:]) * np.sin(np.diff(lon) / 2) ** 2
    cum = np.concatenate([[0.0], np.cumsum(2 * R * np.arcsin(np.sqrt(h)))])
    radii = np.full(len(sm), np.inf)
    i = np.arange(3, len(sm) - 3)
    c0 = np.cos(lat[i])
    x1, x2, x3 = lon[i - 3] * R * c0, lon[i] * R * c0, lon[i + 3] * R * c0
    y1, y2, y3 = lat[i - 3] * R, lat[i] * R, lat[i + 3] * R
    A, B, C = np.hypot(x2 - x1, y2 - y1), np.hypot(x3 - x2, y3 - y2), np.hypot(x3 - x1, y3 - y1)
    area2 = np.abs((x2 - x1) * (y3 - y1) - (x3 - x1) * (y2 - y1))
    with np.errstate(divide="ignore", invalid="ignore"):
        r = np.where(area2 < 1e-6, np.inf, A * B * C / (2 * area2))
    radii[i] = np.where(r >= 30, r, np.inf)
    lo = np.searchsorted(cum, edges[:-1], side="left")
    hi = np.searchsorted(cum, edges[1:], side="left")
    return [float(radii[a:b].min()) if b > a else float("inf") for a, b in zip(lo, hi)]


def _p85(values):
    """85th percentile with linear interpolation (numpy's default), without numpy's per-call overhead."""
    v = sorted(values)
    pos = 0.85 * (len(v) - 1)
    lo = int(pos)
    return v[lo] if lo + 1 >= len(v) else v[lo] + (v[lo + 1] - v[lo]) * (pos - lo)


def compute_stretches(route: dict, hazards: list, vehicle: str = "car", night: bool = True, wet: bool = False,
                      glare: bool = False, speeds: dict | None = None) -> list:
    line = [tuple(p) for p in route["line"]]
    cum = geo.cumulative(line)
    total = cum[-1]
    n = max(1, int(np.ceil(total / config.STRETCH_M)))
    edges = [min(total, i * config.STRETCH_M) for i in range(n + 1)]
    edges[-1] = total
    road_type = route.get("road_type", "other")
    posted = route.get("posted_kmh")
    legal = legal_limit(vehicle, road_type)
    lit_ranges = route.get("lit_ranges", [])
    radii = _curvature_by_stretch(line, edges)

    placed = []
    for h in hazards:
        if h.get("status", "open") not in ACTIVE:
            continue
        if h.get("route_id") not in (None, route["id"]):
            continue
        ch, off, _ = geo.project(line, h["lat"], h["lon"])
        if off > 60:
            continue
        placed.append((ch, h))

    out = []
    for i in range(n):
        s, e = edges[i], edges[i + 1]
        lit = any(a <= s and e <= b for a, b in lit_ranges)
        cons = []
        for ch, h in placed:
            # A hazard binds the stretch it is on and the one leading to it.
            if s <= ch < e or (e <= ch < e + config.STRETCH_M):
                c = _constraint(h, night, wet, glare, lit)
                if c:
                    cons.append({"kind": h["kind"], "kmh": round(c[0], 1), "hazard_id": h.get("id"), "text": c[1]})
        cs = physics.curve_speed(radii[i])
        if cs < 120:
            cons.append({"kind": "curve", "kmh": round(cs, 1), "hazard_id": None,
                         "text": f"Curve of radius about {radii[i]:.0f} m: design speed {cs:.0f} km/h."})
        cons.sort(key=lambda c: c["kmh"])
        safe = cons[0]["kmh"] if cons else None
        caps = [v for v in (legal, posted, safe) if v]
        advisory = min(caps) if caps else None
        v85 = None
        if speeds and speeds.get(i):
            v85 = round(float(_p85(speeds[i])), 1)
        gap = None if v85 is None or advisory is None else round(v85 - advisory, 1)
        out.append({
            "id": f"{route['id']}-{i:03d}", "route_id": route["id"], "index": i,
            "start_m": round(s), "end_m": round(e), "line": geo.slice_by_cum(line, cum, s, e),
            "road_type": road_type, "lit": lit, "posted_kmh": posted, "legal_kmh": legal, "vehicle": vehicle,
            "safe_kmh": safe, "advisory_kmh": advisory, "binding": cons[0] if cons else None,
            "constraints": cons, "v85_kmh": v85, "gap_kmh": gap,
            "status": "red" if safe is not None and posted and safe < posted - 10 else
                      ("amber" if safe is not None and posted and safe < posted else "green"),
        })
    return out
