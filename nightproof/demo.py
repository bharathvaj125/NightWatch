"""Seed a DEMO ledger so the dashboard has something to show before field data.

Every demo row is flagged demo=1 and the apps show a DEMO banner. The rows are
produced by running the real pipelines on SYNTHETIC inputs (rendered scenes,
simulated drives); nothing here is a field measurement. Replace it by running
the same pipelines on the team's recordings (see README section 4).
"""
from __future__ import annotations

import base64
import hashlib
import json
import time

import cv2
import numpy as np

from . import config, geo, services
from .synth import drive_log, rear_scene

DEMO = config.DATA / "demo"


def _routes():
    return json.loads((DEMO / "routes.json").read_text(encoding="utf-8"))["routes"]


def _by_id(routes, rid):
    return next(r for r in routes if r["id"] == rid)


def _line(route):
    return [tuple(p) for p in route["line"]]


def _at(route, km):
    return geo.point_at(_line(route), km * 1000)


def _slice(route, km0, km1):
    return geo.slice_line(_line(route), km0 * 1000, km1 * 1000)


# Simulated night drives across Tamil Nadu: (road, from km, to km, source, cruise km/h, humps, potholes,
# rough (start, end, rms), harsh braking). Chainages are metres from the start of the slice.
DRIVES = [
    ("tn-chennai-krishnagiri", 100, 145, "vibration:bus_demo", 72, [6200, 18800, 31500], [9300, 27800],
     [(14000, 14600, 1.6), (36200, 36800, 3.2)], [24400]),
    ("tn-madurai-kanyakumari", 120, 150, "vibration:lorry_demo", 70, [5000, 21000], [12000], [(17000, 17800, 2.4)], []),
    ("tn-chennai-trichy", 150, 175, "vibration:omnibus_demo", 72, [7000], [15500, 20100], [], [11800]),
    ("tn-salem-coimbatore", 60, 85, "vibration:cab_demo", 70, [4000], [19000], [(11000, 12000, 3.0)], []),
    ("tn-krishnagiri-salem", 30, 42, "vibration:tanker_demo", 65, [3500], [8200], [], []),
    ("tn-salem-madurai", 90, 102, "vibration:bus2_demo", 68, [2500, 9000], [], [(5000, 5600, 2.6)], []),
    ("tn-trichy-madurai", 50, 62, "vibration:van_demo", 66, [6000], [3000], [], []),
    ("tn-madurai-rameswaram", 60, 72, "vibration:fishvan_demo", 55, [1500, 7500], [10200], [], []),
    ("tn-trichy-nagapattinam", 40, 52, "vibration:milk_demo", 55, [4500], [2000, 9500], [(6000, 7000, 2.8)], []),
]
PATROL_ROUTE, PATROL_KM = "tn-chennai-krishnagiri", 112.0  # scripts/make_demo_assets.py uses the same


def _photo(kind, seed):
    rng = np.random.default_rng(seed)
    img = np.full((480, 640, 3), (70, 80, 85), np.uint8)
    img[240:] = (60, 62, 64)
    img = cv2.add(img, rng.integers(0, 25, img.shape, dtype=np.uint8))
    if kind == "damaged_road":
        cv2.ellipse(img, (320, 360), (150, 45), 0, 0, 360, (30, 32, 35), -1)
    elif kind == "missing_sign":
        cv2.line(img, (480, 360), (480, 150), (150, 150, 150), 6)
    else:
        cv2.rectangle(img, (220, 280), (420, 400), (40, 90, 120), -1)
    cv2.putText(img, "DEMO (synthetic photo)", (12, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
    return cv2.imencode(".jpg", img)[1].tobytes()


def _signed_meta(img, lat, lon, kind, key):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
    from .ledger.originality import canonical_payload
    nums = key.public_key().public_numbers()
    b64u = lambda i: base64.urlsafe_b64encode(i.to_bytes(32, "big")).rstrip(b"=").decode()
    jwk = {"kty": "EC", "crv": "P-256", "x": b64u(nums.x), "y": b64u(nums.y)}
    meta = {"lat": lat, "lon": lon, "capture_ts": int(time.time() * 1000), "kind": kind, "captured_in_app": True,
            "accuracy_m": 9, "motion": [[0.02 * (i % 5), 0.1, 9.8 + 0.04 * (i % 3)] for i in range(12)],
            "public_key": jwk}
    der = key.sign(canonical_payload(hashlib.sha256(img).hexdigest(), meta), ec.ECDSA(hashes.SHA256()))
    r, s = decode_dss_signature(der)
    meta["signature"] = base64.b64encode(r.to_bytes(32, "big") + s.to_bytes(32, "big")).decode()
    return meta


def seed_demo(ledger, verbose=True):
    t0 = time.time()
    say = print if verbose else (lambda *a: None)
    say("[demo] seeding a DEMO ledger from synthetic inputs (first run only)...")
    routes = _routes()
    for r in routes:
        ledger.add_route(r, demo=True)
    nh = _by_id(routes, PATROL_ROUTE)
    rural = next(r for r in routes if r["authority"].get("class") == "PMGSY")

    # Vibration: simulated night drives on each corridor and the village road.
    for k, (rid, a, b, source, kmh, humps, pots, rough, harsh) in enumerate(DRIVES):
        d = drive_log(_slice(_by_id(routes, rid), a, b), humps=humps, harsh=harsh, potholes=pots, rough=rough,
                      cruise_kmh=kmh, seed=11 + k)
        services.record_vibration(ledger, d, demo=True, source=source)
    d = drive_log(_line(rural), humps=[1800, 6400], potholes=[3300, 3420, 8100],
                  rough=[(2900, 4100, 3.2), (7600, 8600, 1.7)], cruise_kmh=40, seed=40)
    services.record_vibration(ledger, d, demo=True, source="vibration:milkvan_demo")

    # Anonymous night speeds on every stretch (stand-in for tracker / app averages).
    rng = np.random.default_rng(5)
    rows, now = [], time.time()
    for r in routes:
        n_st = int(geo.cumulative(_line(r))[-1] // config.STRETCH_M) + 1
        mean = 74 if r["road_type"] == "four_lane" else (60 if (r.get("posted_kmh") or 50) >= 60 else 44)
        for i in range(n_st):
            for v in rng.normal(mean, 9, 12):
                rows.append((r["id"], i, float(max(25, v)), now, 1))
    ledger.add_speeds(rows)

    # Patrol: cached result of the synthetic patrol clip (scripts/make_demo_assets.py).
    cached = DEMO / "patrol_result.json"
    if cached.exists():
        res = json.loads(cached.read_text(encoding="utf-8"))
        for v in res["vehicles"]:
            snap = DEMO / f"patrol_snap_{v['track']}.jpg"
            if snap.exists():
                v["snapshot_jpg"] = snap.read_bytes()
        services.record_patrol(ledger, res, demo=True, source="patrol:demo_clip")

    # Tape checks at a truck lay-by on NH-48 near Vellore (synthetic rear photos).
    from .vision import check_vehicle
    lay = _at(nh, 121.3)
    for i, (tape, cover) in enumerate([("fake", 0.9), ("none", 0.0), ("genuine", 0.4)]):
        nf, fl, _ = rear_scene(tape=tape, cover=cover, seed=40 + i)
        r = check_vehicle(fl, nf)
        services.record_visibility(ledger, r, lay[0] + 0.0004 * i, lay[1], demo=True, source="rto_night_drive:demo")

    # Citizen reports, signed like the phone app signs them.
    from cryptography.hazmat.primitives.asymmetric import ec
    from .ledger import check_report
    keys = [ec.generate_private_key(ec.SECP256R1()) for _ in range(3)]
    reports = [("damaged_road", _at(rural, 3.36), "Big pit after the culvert, bikes fall at night", 0),
               ("damaged_road", _at(rural, 3.37), "Same pit, still not filled", 1),
               ("missing_sign", _at(nh, 130.2), "Speed breaker sign knocked down", 2),
               ("obstruction", _at(nh, 138.9), "Sand heap on the left lane, no reflector", 0),
               ("obstruction", _at(_by_id(routes, "tn-madurai-rameswaram"), 96.4), "Fishing nets and boxes left on the shoulder", 1),
               ("damaged_road", _at(_by_id(routes, "tn-trichy-nagapattinam"), 71.8), "Road edge broken near the bridge", 2),
               ("missing_sign", _at(_by_id(routes, "tn-salem-madurai"), 150.5), "Curve warning board missing", 0),
               ("obstruction", _at(_by_id(routes, "tn-chennai-trichy"), 60.2), "Broken-down lorry, no triangle", 1)]
    for k, (kind, (lat, lon), note, who) in enumerate(reports):
        img = _photo(kind, k)
        meta = _signed_meta(img, lat, lon, kind, keys[who])
        chk = check_report(img, meta, ledger)
        if chk["accepted"]:
            ledger.report(kind, lat, lon, "citizen", media=services.save_media(img), checks=chk["checks"],
                          reporter_id=chk["reporter_id"], phash=chk["phash"], demo=True,
                          attrs={"note": note, "trust": chk["weight"]})

    # Show the loop: one pothole fixed and verified by a later drive.
    pots = [h for h in ledger.hazards(kind="pothole") if h["route_id"] == nh["id"]]
    if pots:
        h = pots[-1]
        ledger.set_status(h["id"], "assigned", "officer:demo", "work order issued")
        ledger.set_status(h["id"], "fix_reported", "contractor:demo", "patched")
        ledger.verify_fix(h["id"], "vibration:bus_demo", {"method": "vibration", "events_near": [],
                                                         "passed_location": True}, fixed=True)
    dv = ledger.hazards(kind="dark_vehicle")
    if dv:
        ledger.set_status(dv[0]["id"], "assigned", "officer:demo", "patrol sent")
    say(f"[demo] done in {time.time() - t0:.0f} s: {ledger.stats()}")
