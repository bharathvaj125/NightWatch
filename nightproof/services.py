"""Glue between the measurement modules and the hazard ledger.

The API server and the demo seeder both call these, so the demo data goes
through exactly the code path real data does.
"""
from __future__ import annotations

import time
import uuid

import numpy as np

from . import config, geo
from .speed import compute_stretches, physics
from .vibration import analyse as analyse_vibration


def save_media(data: bytes, ext: str = "jpg") -> str:
    config.MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4().hex[:16]}.{ext}"
    (config.MEDIA_DIR / name).write_bytes(data)
    return f"/media/{name}"


# ---------------------------------------------------------------- vision
def record_visibility(ledger, result: dict, lat=None, lon=None, demo=False, source="drive_selfcheck"):
    """Store a visibility check; a FAIL with a location becomes a vehicle hazard."""
    media = save_media(result.pop("_annotated")) if result.get("_annotated") else None
    if result.get("seeing") and result["seeing"].get("est_seeing_m"):
        result["seeing"]["safe_kmh"] = round(physics.speed_to_stop_within(result["seeing"]["est_seeing_m"]), 1)
    result["annotated_url"] = media
    hid = None
    if lat is not None and lon is not None and result["verdict"] in ("FAIL", "WARN"):
        hid, _ = ledger.report(
            "tape_fail", float(lat), float(lon), source, measurement=_slim(result), media=media, demo=demo,
            attrs={"score": result["score"], "verdict": result["verdict"],
                   "conspicuity": (result.get("seeing") or {}).get("light_vs_compliant"),
                   "reason": result["reasons"][0] if result["reasons"] else None}, merge=False)
    result["hazard_id"] = hid
    return result


def _slim(r):
    return {k: r[k] for k in ("verdict", "score", "components", "reasons", "warnings", "seeing", "calibration") if k in r}


# ---------------------------------------------------------------- patrol
def record_patrol(ledger, result: dict, demo=False, source="patrol_dashcam"):
    created = []
    for v in result.get("vehicles", []):
        snap = v.pop("snapshot_jpg", None)
        if not (v["stopped"] and v["dark"]) or v.get("lat") is None:
            continue
        media = save_media(snap) if snap else None
        v["snapshot_url"] = media
        seeing = physics.seeing_distance(v["conspicuity"])
        hid, merged = ledger.report(
            "dark_vehicle", v["lat"], v["lon"], source, measurement=v, media=media, demo=demo,
            attrs={"conspicuity": v["conspicuity"], "darkness": v["darkness"], "seeing_m": round(seeing, 1),
                   "camera_first_seen_m": v["first_seen_m"], "side": "left" if v["lateral_m"] < 0 else "right"})
        v["hazard_id"] = hid
        created.append({"hazard_id": hid, "merged": merged})
    for v in result.get("vehicles", []):
        v.pop("snapshot_jpg", None)
    result["hazards"] = created
    return result


# ------------------------------------------------------------- vibration
def record_vibration(ledger, drive: dict, demo=False, source="vibration", night=True):
    res = analyse_vibration(drive)
    made = []
    for ev in res["events"]:
        if ev.get("lat") is None:
            continue
        attrs = {"peak_g": ev["peak_g"], "speed_kmh": ev["speed_kmh"]}
        if ev["kind"] == "hump":
            attrs.update({"harsh": ev.get("harsh", False), "marked": None, "note": ev.get("note")})
        hid, merged = ledger.report(ev["kind"], ev["lat"], ev["lon"], source, measurement=ev, attrs=attrs, demo=demo)
        made.append({"hazard_id": hid, "kind": ev["kind"], "merged": merged})
    rough_rows, speed_rows = [], []
    now = time.time()
    for seg in res["segments"]:
        route, off, ch, _ = ledger.nearest_route(seg["lat"], seg["lon"])
        if route is None or off > 60:
            continue
        idx = int(ch // config.STRETCH_M)
        rough_rows.append((route["id"], idx, seg["rms"], seg["class"], now, source))
        speed_rows.append((route["id"], idx, seg["speed_kmh"], now, int(night)))
        if seg["class"] != "smooth":
            hid, merged = ledger.report("surface", seg["lat"], seg["lon"], source, measurement=seg, demo=demo,
                                        attrs={"class": seg["class"], "rms": seg["rms"]})
            made.append({"hazard_id": hid, "kind": "surface", "merged": merged})
    ledger.add_roughness(rough_rows)
    ledger.add_speeds(speed_rows)
    res["hazards"] = made
    return res


# --------------------------------------------------------- safe speed etc.
CACHE_MAX = 60  # stretch lists kept in memory (Render's free plan has 512 MB)


def _road_version(ledger, route_id):
    """What the stretches of one road depend on: its open hazards and its measured speeds. A report on
    one road then recomputes only that road, not the whole state (two indexed counts, well under 1 ms)."""
    with ledger._lock:
        c = ledger.conn
        h = c.execute("SELECT COUNT(*), COALESCE(MAX(updated_at), 0), COALESCE(SUM(reports), 0) FROM hazards "
                      "WHERE route_id=? AND status NOT IN ('closed','rejected')", (route_id,)).fetchone()
        s = c.execute("SELECT COUNT(*), COALESCE(MAX(ts), 0) FROM speeds WHERE route_id=?", (route_id,)).fetchone()
    return tuple(h) + tuple(s)


def stretches(ledger, route_id, vehicle="car", night=True, wet=False, glare=False):
    key = ("stretches", route_id, vehicle, bool(night), bool(wet), bool(glare), _road_version(ledger, route_id))
    with ledger._lock:  # requests run on several threads
        hit = ledger.cache.get(key)
        if hit is not None:
            ledger.cache.move_to_end(key)
            return hit
    route = ledger.route(route_id)
    if route is None:
        raise KeyError(route_id)
    hz = ledger.hazards(route_id=route_id, active_only=True, limit=5000)
    out = compute_stretches(route, hz, vehicle=vehicle, night=night, wet=wet, glare=glare,
                            speeds=ledger.speeds_by_stretch(route_id, night=night))
    with ledger._lock:
        ledger.cache[key] = out
        while len(ledger.cache) > CACHE_MAX:  # least recently used first; about 1.2 MB per road and setting
            ledger.cache.popitem(last=False)
    return out


def network(ledger, vehicle="car", night=True, wet=False, glare=False):
    """Every road at once, as runs of same-coloured stretches: small enough to
    draw the whole state, with per-road counts for the overview."""
    feats, summary = [], []
    for r in ledger.routes():
        st = stretches(ledger, r["id"], vehicle, night, wet, glare)
        if not st:
            continue
        run = [st[0]]
        def flush(run):
            line = [run[0]["line"][0]] + [p for s in run for p in s["line"][1:]]
            safe = [s["safe_kmh"] for s in run if s["safe_kmh"] is not None]
            feats.append({"route_id": r["id"], "status": run[0]["status"], "from_m": run[0]["start_m"],
                          "to_m": run[-1]["end_m"], "min_safe": min(safe) if safe else None,
                          "posted": run[0]["posted_kmh"], "line": line})
        for s in st[1:]:
            if s["status"] == run[-1]["status"]:
                run.append(s)
            else:
                flush(run)
                run = [s]
        flush(run)
        summary.append({"id": r["id"], "name": r["name"], "km": round(st[-1]["end_m"] / 1000, 1),
                        "red": sum(s["status"] == "red" for s in st), "amber": sum(s["status"] == "amber" for s in st),
                        "stretches": len(st)})
    return {"segments": feats, "roads": summary}


def advice(ledger, lat, lon, vehicle="car", heading=None, night=True, ahead_m=1500):
    route, off, ch, side = ledger.nearest_route(lat, lon)
    if route is None or off > 80:
        return {"on_route": False, "message": "Not on a NightProof pilot road."}
    st = stretches(ledger, route["id"], vehicle=vehicle, night=night)
    idx = min(len(st) - 1, int(ch // config.STRETCH_M))
    line = [tuple(p) for p in route["line"]]
    forward = True
    if heading is not None:
        p0, p1 = geo.point_at(line, max(0, ch - 20)), geo.point_at(line, ch + 20)
        rb = geo.bearing(*p0, *p1)
        forward = abs(((float(heading) - rb) + 180) % 360 - 180) < 90
    alerts = []
    for h in ledger.hazards(route_id=route["id"], active_only=True, limit=5000):
        if h["chainage_m"] is None:
            continue
        d = (h["chainage_m"] - ch) if forward else (ch - h["chainage_m"])
        if 0 < d <= ahead_m:
            alerts.append({"hazard_id": h["id"], "kind": h["kind"], "distance_m": round(d), "title": h["title"],
                           "side": h["attrs"].get("side"), "status": h["status"]})
    alerts.sort(key=lambda a: a["distance_m"])
    cur = st[idx]
    nxt = [s for s in st[idx + 1: idx + 8]] if forward else [s for s in st[max(0, idx - 7): idx]][::-1]
    slow_to = min([s["advisory_kmh"] for s in [cur] + nxt[:2] if s["advisory_kmh"]], default=cur["advisory_kmh"])
    for a in alerts:
        a["say"] = _phrase(a, slow_to)
    return {"on_route": True, "route": {"id": route["id"], "name": route["name"]}, "chainage_m": round(ch),
            "stretch": cur, "legal_kmh": cur["legal_kmh"], "posted_kmh": cur["posted_kmh"], "safe_kmh": cur["safe_kmh"],
            "advisory_kmh": cur["advisory_kmh"], "slow_to_kmh": slow_to, "alerts": alerts[:5], "forward": forward}


def _phrase(a, slow_to):
    d = int(round(a["distance_m"], -1))
    what = {"dark_vehicle": f"Dark truck stopped on the {a.get('side') or 'left'}", "hump": "Speed breaker",
            "pothole": "Pothole", "surface": "Rough road", "obstruction": "Obstruction",
            "damaged_road": "Damaged road", "tape_fail": None}.get(a["kind"], a["title"])
    if what is None:
        return None
    return f"{what} in {d} metres. Slow to {slow_to:.0f}." if slow_to else f"{what} in {d} metres."


def proof(ledger, route_id=None):
    """Before and after: what was found, what was fixed, how the speed gap moved."""
    rows = ledger.hazards(route_id=route_id, limit=10000)
    closed = [h for h in rows if h["status"] == "closed"]
    by_kind = {}
    for h in rows:
        k = by_kind.setdefault(h["kind"], {"found": 0, "fixed": 0, "open": 0, "days_to_fix": []})
        k["found"] += 1
        if h["status"] == "closed":
            k["fixed"] += 1
            k["days_to_fix"].append((h["closed_at"] - h["created_at"]) / 86400)
        elif h["status"] != "rejected":
            k["open"] += 1
    for k in by_kind.values():
        d = k.pop("days_to_fix")
        k["median_days_to_fix"] = round(float(np.median(d)), 1) if d else None
    out = {"by_kind": by_kind, "closed": len(closed), "total": len(rows),
           "crashes": None, "crash_note": "No eDAR crash records loaded. Under MoRTH's data-sharing policy (Aug 2025) "
                                          "the pilot would load night rear-end crashes for the same stretches."}
    if route_id:
        route = ledger.route(route_id)
        hz_all = ledger.hazards(route_id=route_id, limit=10000)
        now_active = [h for h in hz_all if h["status"] not in ("closed", "rejected")]
        before = [dict(h, status="open") for h in hz_all if h["status"] != "rejected"]
        a = compute_stretches(route, before, vehicle="goods")
        b = compute_stretches(route, now_active, vehicle="goods")
        red = lambda st: sum(1 for s in st if s["status"] == "red")
        out["stretches"] = {"red_before": red(a), "red_now": red(b), "total": len(b),
                            "lowest_safe_before": min((s["safe_kmh"] for s in a if s["safe_kmh"]), default=None),
                            "lowest_safe_now": min((s["safe_kmh"] for s in b if s["safe_kmh"]), default=None)}
    return out
