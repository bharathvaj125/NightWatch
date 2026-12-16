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
    cum = geo.cumulative([tuple(p) for p in sm])
    radii = [float("inf")] * len(sm)
    for i in range(3, len(sm) - 3):
        r = geo.circle_radius(tuple(sm[i - 3]), tuple(sm[i]), tuple(sm[i + 3]))
        radii[i] = r if r >= 30 else float("inf")
    out = []
    for s_, e in zip(edges[:-1], edges[1:]):
        r = [radii[i] for i, c in enumerate(cum) if s_ <= c < e]
        out.append(min(r) if r else float("inf"))
    return out


def compute_stretches(route: dict, hazards: list, vehicle: str = "car", night: bool = True, wet: bool = False,
                      glare: bool = False, speeds: dict | None = None) -> list:
    line = [tuple(p) for p in route["line"]]
    total = geo.cumulative(line)[-1]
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
            v85 = round(float(np.percentile(speeds[i], 85)), 1)
        gap = None if v85 is None or advisory is None else round(v85 - advisory, 1)
        out.append({
            "id": f"{route['id']}-{i:03d}", "route_id": route["id"], "index": i,
            "start_m": round(s), "end_m": round(e), "line": [list(p) for p in geo.slice_line(line, s, e)],
            "road_type": road_type, "lit": lit, "posted_kmh": posted, "legal_kmh": legal, "vehicle": vehicle,
            "safe_kmh": safe, "advisory_kmh": advisory, "binding": cons[0] if cons else None,
            "constraints": cons, "v85_kmh": v85, "gap_kmh": gap,
            "status": "red" if safe is not None and posted and safe < posted - 10 else
                      ("amber" if safe is not None and posted and safe < posted else "green"),
        })
    return out
