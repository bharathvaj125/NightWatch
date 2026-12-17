"""Render the SYNTHETIC demo assets and samples.

    python scripts/make_demo_assets.py

Writes:
  data/demo/patrol_demo.mp4 + patrol_gps.csv   synthetic night patrol clip on NH-48 (Tamil Nadu)
  data/demo/patrol_result.json + snapshots     its analysis, used to seed the demo ledger
  data/synthetic/                              flash/no-flash pairs, card shots, a drive log
All of it is synthetic and labelled so; real results come from data/samples.
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from nightproof import geo  # noqa: E402
from nightproof.demo import PATROL_KM, PATROL_ROUTE  # noqa: E402
from nightproof.patrol import analyse_video  # noqa: E402
from nightproof.synth import card_scene, drive_log, patrol_frames, rear_scene, write_video  # noqa: E402
from nightproof.vibration import to_csv  # noqa: E402

DEMO = ROOT / "data" / "demo"
SYN = ROOT / "data" / "synthetic"


def main():
    SYN.mkdir(parents=True, exist_ok=True)
    # 1. Flash / no-flash pairs.
    cases = {"genuine": dict(tape="genuine"), "fake": dict(tape="fake"), "worn": dict(tape="worn"),
             "none": dict(tape="none"), "partial": dict(tape="genuine", cover=0.4),
             "one_lamp": dict(tape="genuine", lamps="left"), "painted": dict(tape="none", painted=True)}
    labels = []
    for name, kw in cases.items():
        nf, fl, truth = rear_scene(**kw, seed=7)
        cv2.imwrite(str(SYN / f"rear_{name}_noflash.jpg"), nf, [cv2.IMWRITE_JPEG_QUALITY, 92])
        cv2.imwrite(str(SYN / f"rear_{name}_flash.jpg"), fl, [cv2.IMWRITE_JPEG_QUALITY, 92])
        labels.append({"case": name, "compliant": truth["compliant"], **{k: truth[k] for k in ("tape", "cover", "lamps")}})
    (SYN / "rear_labels.json").write_text(json.dumps(labels, indent=1))
    for share, name in ((1.0, "genuine"), (0.12, "fake")):
        a, b = card_scene(share)
        cv2.imwrite(str(SYN / f"card_{name}_noflash.jpg"), a)
        cv2.imwrite(str(SYN / f"card_{name}_flash.jpg"), b)
    print("pairs written")

    routes = json.loads((DEMO / "routes.json").read_text(encoding="utf-8"))["routes"]
    nh = [tuple(p) for p in next(r for r in routes if r["id"] == PATROL_ROUTE)["line"]]
    # 2. A short drive log for the upload demo (village road).
    rural = [tuple(p) for p in next(r for r in routes if r["authority"].get("class") == "PMGSY")["line"]]
    d = drive_log(rural[:120], humps=[900], potholes=[2100], rough=[(1500, 2400, 3.0)], cruise_kmh=40, seed=3)
    (SYN / "drive_rural_demo.csv").write_text(to_csv(d))
    print("drive log written")

    # 3. Patrol clip on NH-48 near Vellore, 60 km/h.
    fps, ego = 10.0, 60.0
    frames, _ = patrol_frames(fps=fps, ego_kmh=ego, seed=1)
    mp4 = DEMO / "patrol_demo.mp4"
    write_video(frames, mp4, fps)
    with open(DEMO / "patrol_gps.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["t", "lat", "lon", "speed"])
        for i in range(int(len(frames) / fps) + 2):
            lat, lon = geo.point_at(nh, PATROL_KM * 1000 + i * ego / 3.6)
            w.writerow([i, f"{lat:.6f}", f"{lon:.6f}", f"{ego / 3.6:.3f}"])
    g = np.genfromtxt(DEMO / "patrol_gps.csv", delimiter=",", names=True)
    gps = {"t": g["t"], "lat": g["lat"], "lon": g["lon"], "speed": g["speed"]}
    res = analyse_video(mp4, gps=gps)
    for v in res["vehicles"]:
        snap = v.pop("snapshot_jpg", None)
        if snap:
            (DEMO / f"patrol_snap_{v['track']}.jpg").write_bytes(snap)
    res.pop("dark_stopped", None)
    (DEMO / "patrol_result.json").write_text(json.dumps(res, indent=1, default=float))
    print("patrol:", [(v["track"], v["stopped"], v["dark"], v["conspicuity"]) for v in res["vehicles"]])


if __name__ == "__main__":
    main()
