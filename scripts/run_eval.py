"""Measure the rear check, the reference card and the vibration detector.

    python scripts/run_eval.py              # synthetic + any field samples
    python scripts/run_eval.py --field-only # only data/samples

Field samples: data/samples/labels.csv (see data/samples/README.md).
Writes results/eval.json, results/eval.md and a failure gallery in results/failures/.
Synthetic numbers show the code works as designed; only field numbers are evidence.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from nightproof import geo  # noqa: E402
from nightproof.synth import card_scene, drive_log, rear_scene  # noqa: E402
from nightproof.vibration import analyse  # noqa: E402
from nightproof.vision import check_tape, check_vehicle  # noqa: E402

RES = ROOT / "results"
SAMPLES = ROOT / "data" / "samples"


def binary(rows):
    """rows: (truth_compliant, predicted_pass). Non-compliant is the positive class."""
    tp = sum(1 for t, p in rows if not t and not p)
    fn = sum(1 for t, p in rows if not t and p)
    fp = sum(1 for t, p in rows if t and not p)
    tn = sum(1 for t, p in rows if t and p)
    n = len(rows)
    return {"n": n, "tp": tp, "fn": fn, "fp": fp, "tn": tn,
            "accuracy": round((tp + tn) / n, 3) if n else None,
            "recall_noncompliant": round(tp / (tp + fn), 3) if tp + fn else None,
            "false_alarm_rate": round(fp / (fp + tn), 3) if fp + tn else None}


def synthetic_rear():
    cases = []
    for seed in range(6):
        for kw, ok in ((dict(tape="genuine"), True), (dict(tape="genuine", lamps="left"), True),
                       (dict(tape="genuine", plate_colour="white"), True), (dict(tape="genuine", plate_clip=True), True),
                       (dict(tape="fake"), False), (dict(tape="worn"), False), (dict(tape="none"), False),
                       (dict(tape="genuine", cover=0.4), False), (dict(tape="none", painted=True), False)):
            cases.append((kw, ok, seed))
    rows, fails, ms = [], [], []
    for kw, ok, seed in cases:
        nf, fl, _ = rear_scene(**kw, seed=100 + seed)
        r = check_vehicle(fl, nf, annotate=False)
        ms.append(r["ms"])
        rows.append((ok, r["verdict"] == "PASS"))
        if ok != (r["verdict"] == "PASS"):
            fails.append({"case": kw, "seed": seed, "verdict": r["verdict"], "score": r["score"], "reasons": r["reasons"]})
    return {"metrics": binary(rows), "median_ms": float(np.median(ms)), "failures": fails}


def synthetic_card():
    rows = []
    for share in (1.0, 0.9, 0.75, 0.5, 0.35, 0.2, 0.12, 0.0):
        for seed in range(3):
            a, b = card_scene(share, seed=seed)
            r = check_tape(b, a)
            rows.append({"share": share, "measured": r.get("share"), "verdict": r["verdict"]})
    err = [abs(x["measured"] - x["share"]) for x in rows if x["measured"] is not None and x["share"] > 0]
    return {"rows": rows, "mean_abs_error": round(float(np.mean(err)), 3)}


def synthetic_vibration():
    line = [(20.0, 85.0), (20.0, 85.06)]
    truth_h, truth_p = [800, 2600, 4400], [1700, 3500, 5200]
    found_h = found_p = false = 0
    runs = 0
    for seed in range(5):
        for kmh in (30, 45, 60):
            d = drive_log(line, humps=truth_h, potholes=truth_p, cruise_kmh=kmh, seed=seed)
            ev = analyse(d)["events"]
            runs += 1
            ch = lambda e: geo.haversine(20.0, 85.0, e["lat"], e["lon"])
            hs = [ch(e) for e in ev if e["kind"] == "hump"]
            ps = [ch(e) for e in ev if e["kind"] == "pothole"]
            found_h += sum(any(abs(x - t) < 30 for x in hs) for t in truth_h)
            found_p += sum(any(abs(x - t) < 30 for x in ps) for t in truth_p)
            false += sum(not any(abs(x - t) < 30 for t in truth_h + truth_p) for x in hs + ps)
    return {"hump_recall": round(found_h / (3 * runs), 3), "pothole_recall": round(found_p / (3 * runs), 3),
            "false_events_per_run": round(false / runs, 2), "runs": runs}


def field_rear():
    lab = SAMPLES / "labels.csv"
    if not lab.exists():
        return None
    rows, fails, per = [], [], []
    (RES / "failures").mkdir(parents=True, exist_ok=True)
    for r in csv.DictReader(open(lab, encoding="utf-8")):
        if not r.get("flash") or not (r.get("compliant") or "").strip():  # no human label: not evidence
            continue
        fl, nf = SAMPLES / r["flash"], (SAMPLES / r["noflash"]) if r.get("noflash") else None
        if not fl.exists():
            continue
        out = check_vehicle(str(fl), str(nf) if nf and nf.exists() else None, r.get("vehicle_class") or "heavy")
        if out["score"] is None:                                       # the app asked for a new photo: not a right or wrong call
            print(f"not scored: {fl.name}: {out['verdict']}")
            continue
        ok = r["compliant"].strip().lower() in ("1", "yes", "true", "y")
        got = out["verdict"] == "PASS"
        rows.append((ok, got))
        per.append({"id": r.get("id"), "truth": ok, "verdict": out["verdict"], "score": out["score"],
                    "condition": r.get("condition", ""), "phone": r.get("phone", "")})
        if ok != got:
            name = f"{r.get('id') or fl.stem}.jpg"
            (RES / "failures" / name).write_bytes(out["_annotated"])
            fails.append({**per[-1], "image": f"failures/{name}", "reasons": out["reasons"]})
    if not rows:
        return None
    by_cond = {}
    for p in per:
        by_cond.setdefault(p["condition"] or "unlabelled", []).append((p["truth"], p["verdict"] == "PASS"))
    return {"metrics": binary(rows), "by_condition": {k: binary(v) for k, v in by_cond.items()},
            "failures": fails, "rows": per}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--field-only", action="store_true")
    a = ap.parse_args()
    RES.mkdir(exist_ok=True)
    t0 = time.time()
    out = {"generated": time.strftime("%Y-%m-%d %H:%M"), "field_rear": field_rear()}
    if not a.field_only:
        out["synthetic_rear"] = synthetic_rear()
        out["synthetic_card"] = synthetic_card()
        out["synthetic_vibration"] = synthetic_vibration()
    (RES / "eval.json").write_text(json.dumps(out, indent=1, default=str))
    md = [f"# NightProof evaluation ({out['generated']})", "",
          "Synthetic results show the code does what it was designed to do on rendered scenes. "
          "They are NOT evidence of field accuracy. Field results come only from data/samples.", ""]
    f = out["field_rear"]
    md += ["## Field: rear check", ""]
    if f:
        m = f["metrics"]
        md += [f"{m['n']} vehicles. Accuracy {m['accuracy']}, non-compliant recall {m['recall_noncompliant']}, "
               f"false alarms {m['false_alarm_rate']} (TP {m['tp']}, FN {m['fn']}, FP {m['fp']}, TN {m['tn']}).", ""]
        md += ["| condition | n | accuracy | recall | false alarms |", "|---|---|---|---|---|"]
        md += [f"| {k} | {v['n']} | {v['accuracy']} | {v['recall_noncompliant']} | {v['false_alarm_rate']} |"
               for k, v in f["by_condition"].items()]
        md += ["", f"{len(f['failures'])} failure(s), images in results/failures/."]
    else:
        md += ["No field samples yet (data/samples/labels.csv)."]
    if not a.field_only:
        s = out["synthetic_rear"]["metrics"]
        md += ["", "## Synthetic: rear check", "",
               f"{s['n']} rendered pairs: accuracy {s['accuracy']}, non-compliant recall {s['recall_noncompliant']}, "
               f"false alarms {s['false_alarm_rate']}. Median {out['synthetic_rear']['median_ms']:.0f} ms per check.",
               "", "## Synthetic: reference card", "",
               f"Mean absolute error of measured tape share: {out['synthetic_card']['mean_abs_error']}.",
               "", "## Synthetic: vibration", "",
               f"Hump recall {out['synthetic_vibration']['hump_recall']}, pothole recall "
               f"{out['synthetic_vibration']['pothole_recall']}, false events per run "
               f"{out['synthetic_vibration']['false_events_per_run']} ({out['synthetic_vibration']['runs']} runs)."]
    (RES / "eval.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))
    print(f"\n({time.time() - t0:.0f} s)")


if __name__ == "__main__":
    main()
