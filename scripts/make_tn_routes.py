"""Build data/demo/routes.json: Tamil Nadu national-highway corridors + one village road.

Geometry comes from OpenStreetMap (ODbL) through the public OSRM demo router.
Authorities, posted limits and lit sections are illustrative, not official records.
Run once; the result is committed so the app never needs the network for it.

    python scripts/make_tn_routes.py
"""
from __future__ import annotations

import json
import math
import sys
import time
import urllib.request
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "demo" / "routes.json"
OSRM = "https://router.project-osrm.org/route/v1/driving/"

# (lat, lon) of towns the corridor passes through.
P = {
    "Chennai (Maduravoyal)": (13.0650, 80.1600), "Sriperumbudur": (12.9675, 79.9419), "Vellore": (12.9165, 79.1325),
    "Krishnagiri": (12.5186, 78.2137), "Dharmapuri": (12.1211, 78.1582), "Salem": (11.6643, 78.1460),
    "Namakkal": (11.2189, 78.1677), "Karur": (10.9601, 78.0766), "Dindigul": (10.3673, 77.9803),
    "Madurai": (9.9252, 78.1198), "Virudhunagar": (9.5680, 77.9624), "Tirunelveli": (8.7139, 77.7567),
    "Kanyakumari": (8.0883, 77.5385), "Chennai (Tambaram)": (12.9249, 80.1000), "Chengalpattu": (12.6819, 79.9888),
    "Tindivanam": (12.2340, 79.6550), "Villupuram": (11.9401, 79.4861), "Perambalur": (11.2342, 78.8807),
    "Tiruchirappalli": (10.7905, 78.7047), "Melur": (10.0313, 78.3381), "Sankagiri": (11.4745, 77.8686),
    "Perundurai": (11.2754, 77.5871), "Avinashi": (11.1925, 77.2689), "Coimbatore": (11.0620, 77.0880),
    "Bhavani": (11.4455, 77.6827),
    "Paramakudi": (9.5440, 78.5910), "Ramanathapuram": (9.3639, 78.8395), "Rameswaram": (9.2876, 79.3129),
    "Thanjavur": (10.7870, 79.1378), "Thiruvarur": (10.7661, 79.6344), "Nagapattinam": (10.7672, 79.8449),
}

NHAI = lambda unit: {"class": "NH", "name": f"NHAI project unit {unit} (demo)", "patrol": "TN Highway Patrol (demo)"}
CORRIDORS = [
    ("tn-chennai-krishnagiri", "Chennai – Vellore – Krishnagiri", ["Chennai (Maduravoyal)", "Sriperumbudur", "Vellore", "Krishnagiri"], "four_lane", 80, NHAI("Vellore")),
    ("tn-krishnagiri-salem", "Krishnagiri – Dharmapuri – Salem", ["Krishnagiri", "Dharmapuri", "Salem"], "four_lane", 80, NHAI("Krishnagiri")),
    ("tn-salem-madurai", "Salem – Namakkal – Karur – Madurai", ["Salem", "Namakkal", "Karur", "Dindigul", "Madurai"], "four_lane", 80, NHAI("Madurai")),
    ("tn-madurai-kanyakumari", "Madurai – Tirunelveli – Kanyakumari", ["Madurai", "Virudhunagar", "Tirunelveli", "Kanyakumari"], "four_lane", 80, NHAI("Tirunelveli")),
    ("tn-chennai-trichy", "Chennai – Villupuram – Tiruchirappalli (GST Road)", ["Chennai (Tambaram)", "Chengalpattu", "Tindivanam", "Villupuram", "Perambalur", "Tiruchirappalli"], "four_lane", 80, NHAI("Villupuram")),
    ("tn-trichy-madurai", "Tiruchirappalli – Melur – Madurai", ["Tiruchirappalli", "Melur", "Madurai"], "four_lane", 80, NHAI("Tiruchirappalli")),
    ("tn-salem-coimbatore", "Salem – Erode – Coimbatore", ["Salem", "Sankagiri", "Bhavani", "Perundurai", "Avinashi", "Coimbatore"], "four_lane", 80, NHAI("Coimbatore")),
    ("tn-madurai-rameswaram", "Madurai – Ramanathapuram – Rameswaram", ["Madurai", "Paramakudi", "Ramanathapuram", "Rameswaram"], "other", 60, NHAI("Ramanathapuram")),
    ("tn-trichy-nagapattinam", "Tiruchirappalli – Thanjavur – Nagapattinam", ["Tiruchirappalli", "Thanjavur", "Thiruvarur", "Nagapattinam"], "other", 60, NHAI("Thanjavur")),
]
RURAL_CANDIDATES = [  # village roads near Krishnagiri; the first with no highway number wins
    ((12.4550, 78.0050), (12.4100, 77.9300)),
    ((12.4950, 78.2710), (12.4470, 78.3600)),
    ((12.4220, 78.2210), (12.3700, 78.3000)),
    ((12.5600, 78.1300), (12.6200, 78.0700)),
]


def osrm(points):
    coords = ";".join(f"{lon},{lat}" for lat, lon in points)
    req = urllib.request.Request(OSRM + coords + "?overview=full&geometries=geojson&steps=true",
                                 headers={"User-Agent": "nightproof-route-builder"})
    with urllib.request.urlopen(req, timeout=60) as r:
        d = json.load(r)
    if d.get("code") != "Ok":
        raise RuntimeError(d)
    route = d["routes"][0]
    refs = Counter()
    for leg in route["legs"]:
        for s in leg["steps"]:
            if s.get("ref"):
                refs[s["ref"].split(";")[0].strip()] += s["distance"]
    line = [(lat, lon) for lon, lat in route["geometry"]["coordinates"]]
    return line, route["distance"], refs


def _m(a, b):
    k = math.pi / 180 * 6371000
    return math.hypot((b[1] - a[1]) * k * math.cos(math.radians((a[0] + b[0]) / 2)), (b[0] - a[0]) * k)


def trim_spurs(line, near_m=70, min_m=600, max_m=20000, step=25):
    """Cut out-and-back detours. Town points sit off the highway, so the router drives in and comes back
    the same way; the corridor should stay on the highway."""
    pts = [line[0]]
    for a, b in zip(line, line[1:]):  # densify, keeping every original point
        n = max(1, int(_m(a, b) // step))
        pts += [(a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n) for k in range(1, n + 1)]
    cum = [0.0]
    for a, b in zip(pts, pts[1:]):
        cum.append(cum[-1] + _m(a, b))
    out, i = [], 0
    while i < len(pts):
        out.append(tuple(pts[i]))
        back, j = None, i + 1
        while j < len(pts) and cum[j] - cum[i] <= max_m:
            if cum[j] - cum[i] >= min_m and _m(pts[i], pts[j]) < near_m:
                back = j
            j += 1
        i = back if back else i + 1
    return out


def simplify(line, tol_m=6.0):
    """Douglas-Peucker in a local metric frame; keeps the shape to within tol_m."""
    lat0 = math.radians(sum(p[0] for p in line) / len(line))
    xy = [(math.radians(lon) * 6371000 * math.cos(lat0), math.radians(lat) * 6371000) for lat, lon in line]
    keep = [False] * len(line); keep[0] = keep[-1] = True
    stack = [(0, len(line) - 1)]
    while stack:
        a, b = stack.pop()
        (ax, ay), (bx, by) = xy[a], xy[b]
        dx, dy = bx - ax, by - ay
        L = math.hypot(dx, dy) or 1e-9
        best, idx = 0.0, None
        for i in range(a + 1, b):
            d = abs(dy * (xy[i][0] - ax) - dx * (xy[i][1] - ay)) / L
            if d > best:
                best, idx = d, i
        if idx is not None and best > tol_m:
            keep[idx] = True
            stack += [(a, idx), (idx, b)]
    return [(round(p[0], 6), round(p[1], 6)) for p, k in zip(line, keep) if k]


def main():
    routes = []
    for rid, name, towns, road_type, posted, authority in CORRIDORS:
        line, dist, refs = osrm([P[t] for t in towns])
        top = refs.most_common(1)[0] if refs else None
        main_ref = top[0].replace("NH", "NH-", 1) if top and top[1] > 0.6 * dist and top[0].startswith("NH") else (top[0] if top and top[1] > 0.6 * dist else None)  # only name a highway number that covers most of it
        line = simplify(trim_spurs(line))
        dist = sum(_m(a, b) for a, b in zip(line, line[1:]))
        km = dist / 1000
        # Lit: the first and last 3 km (city approaches). ASSUMPTION for the demo.
        lit = [[0, 3000], [round(dist) - 3000, round(dist)]]
        routes.append({"id": rid, "name": f"{main_ref + ' ' if main_ref else ''}{name}", "ref": main_ref, "state": "Tamil Nadu",
                       "road_type": road_type, "posted_kmh": posted, "authority": authority, "lit_ranges": lit,
                       "towns": towns, "line": line})
        print(f"{rid:26s} {km:6.1f} km  {len(line):5d} pts  refs={dict(refs.most_common(3))}", flush=True)
        time.sleep(1.1)  # be gentle with the free demo router
    for a, b in RURAL_CANDIDATES:
        line, dist, refs = osrm([a, b])
        print("rural candidate", round(dist / 1000, 1), "km", dict(refs))
        if not refs and 5000 < dist < 25000:
            routes.append({"id": "tn-rural-krishnagiri", "name": "Village road near Krishnagiri (PMGSY-style demo)",
                           "ref": None, "state": "Tamil Nadu", "road_type": "other", "posted_kmh": 50,
                           "authority": {"class": "PMGSY", "name": "TN Rural Development & Panchayat Raj (demo)",
                                         "contractor": "Demo Contractor", "maintenance_until": "2029-03"},
                           "lit_ranges": [], "line": simplify(line)})
            break
        time.sleep(1.1)
    else:
        sys.exit("no village road candidate without a highway number; add another pair")
    OUT.write_text(json.dumps({
        "note": f"DEMO corridors in Tamil Nadu. Geometry from OpenStreetMap (ODbL) via the OSRM demo router, fetched "
                f"{date.today():%d %b %Y}. Authorities, posted limits and lit sections are illustrative, not official records.",
        "routes": routes}, separators=(",", ":")), encoding="utf-8")
    total = sum(1 for _ in routes)
    print(f"wrote {OUT} with {total} roads")


if __name__ == "__main__":
    main()
