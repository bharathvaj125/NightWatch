"""Visibility check of one vehicle rear, measured against its own number plate.

Score (0-100):
    E = effective rear coverage: each tape segment counts for its width times
        its quality, where quality = (tape / plate brightness) / genuine ratio,
        capped at 1. Fake tape with full coverage therefore still fails.
    L = tail lamps: 1 both lit, 0.5 one, 0 none (only when the engine runs
        and a no-flash frame exists).
    S = 100 * (0.8 E + 0.2 L), or 100 * E when lamps cannot be checked.
Pass >= 70, Warn 40-69, Fail < 40.

The research doc's first formula, 0.5 C + 0.3 ratio + 0.2 L, let a vehicle
with full coverage of fake tape score 76 and pass. Weighting coverage by
quality fixes that; see README section 3.
"""
from __future__ import annotations

import time

import cv2
import numpy as np

from .. import config
from . import imageio as io
from .plate import find_plate
from .reflect import find_blobs, find_lamps, painted_red_strips, returned_light


def _unusable(f_lin, nf_raw, nf_lin, plate) -> str | None:
    """Why these photos cannot be scored, or None. Without this, a daylight or single photo would get a made-up score."""
    if nf_raw is None:
        return "One photo is not enough. Take a second one from the same place with the torch off."
    lf = io.luminance(f_lin)
    if np.percentile(np.abs(lf - io.luminance(nf_raw)), 99.9) < config.MIN_TORCH_CHANGE:
        return "The two photos look the same. Take one with the torch on and one with it off."
    if plate is not None:
        x, y, w, h = (int(v) for v in plate.box)
        on = float(np.median(lf[y:y + h, x:x + w]))
        off = float(np.median(io.luminance(nf_lin)[y:y + h, x:x + w]))
        if on - off < config.MIN_PLATE_RETURN * on:
            return "The torch added too little light on the number plate. Take both photos in the dark, 5 to 10 m behind the vehicle."
    return None


def _verdict(score: float) -> str:
    if score >= config.PASS_SCORE:
        return "PASS"
    if score >= config.WARN_SCORE:
        return "WARN"
    return "FAIL"


def _overlap(a, b) -> bool:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return ax < bx + bw and bx < ax + aw and ay < by + bh and by < ay + ah


def _rear_roi(plate, blobs, shape, cls):
    h, w = shape[:2]
    spec = config.VEHICLE_CLASSES[cls]
    width = spec["rear_width_m"] * plate.px_per_m
    up = spec["rear_height_m"] * plate.px_per_m
    down = 0.5 * plate.px_per_m
    px, py, pw, ph = plate.box
    pcx, pcy = px + pw / 2, py + ph / 2
    band = [b for b in blobs if b.role != "plate" and pcy - up <= b.cy <= pcy + down
            and abs(b.cx - pcx) <= width]
    cx = pcx
    if band:
        lo = min(b.x for b in band + [_PlateBlob(plate)])
        hi = max(b.x + b.w for b in band + [_PlateBlob(plate)])
        if hi - lo <= width * 1.1:
            cx = (lo + hi) / 2
    x0 = int(max(0, cx - width / 2))
    x1 = int(min(w, cx + width / 2))
    y0 = int(max(0, pcy - up))
    y1 = int(min(h, pcy + down))
    return (x0, y0, max(1, x1 - x0), max(1, y1 - y0)), width


class _PlateBlob:
    def __init__(self, plate):
        self.x, self.y, self.w, self.h = plate.box


def _choose_bracket(flashes, noflash_lin, cls, plate_box):
    """With an exposure bracket, use the frame whose plate is not clipped."""
    best = None
    for i, f in enumerate(flashes):
        lin = io.linear(f)
        diff = returned_light(lin, noflash_lin)
        blobs, labels, _ = find_blobs(diff, f)
        plate = find_plate(blobs, diff, f, labels, cls, plate_box)
        if plate is None:
            key = (2, 0)
        else:
            key = (0 if plate.clipped <= 0.02 else 1, -plate.lum if plate.clipped <= 0.02 else plate.clipped)
        if best is None or key < best[0]:
            best = (key, i)
    return best[1]


def check_vehicle(flash, noflash=None, vehicle_class: str = "heavy", engine_running: bool = True,
                  plate_box=None, vehicle_box=None, calibration: dict | None = None,
                  annotate: bool = True) -> dict:
    t0 = time.perf_counter()
    if vehicle_class not in config.VEHICLE_CLASSES:
        raise ValueError(f"unknown vehicle class {vehicle_class}")
    spec = config.VEHICLE_CLASSES[vehicle_class]
    calib = calibration or config.load_calibration()
    expected = calib["expected_ratio"]
    flashes = flash if isinstance(flash, (list, tuple)) else [flash]
    flashes = [io.fit(io.load(f)) for f in flashes]
    size = flashes[0].shape[:2]
    flashes = [f if f.shape[:2] == size else cv2.resize(f, size[::-1]) for f in flashes]
    warnings, reasons = [], []

    nf_u8 = nf_raw = None
    shift = (0.0, 0.0)
    if noflash is not None:
        nf_u8 = io.fit(io.load(noflash))
        if nf_u8.shape[:2] != size:
            nf_u8 = cv2.resize(nf_u8, size[::-1])
        nf_raw = io.linear(nf_u8)
        nf_u8, shift, _ = io.align_translation(nf_u8, flashes[0])
    nf_lin = None if nf_u8 is None else io.linear(nf_u8)

    pick = _choose_bracket(flashes, nf_lin, vehicle_class, plate_box) if len(flashes) > 1 else 0
    f_u8 = flashes[pick]
    f_lin = io.linear(f_u8)
    diff = returned_light(f_lin, nf_lin)
    blobs, labels, thr = find_blobs(diff, f_u8, roi=vehicle_box)
    plate = find_plate(blobs, diff, f_u8, labels, vehicle_class, plate_box)
    unusable = _unusable(f_lin, nf_raw, nf_lin, plate)
    if unusable:
        plate = None

    if plate is None:
        if not unusable:
            warnings.append("No number plate found, so there is no ruler. If the photo is blurred, brace your elbows and retake from 5 to 10 m; otherwise hold the reference card beside the "
                        "plate, or mark the plate by hand. Brightness below is relative to the brightest "
                        "reflector and is not a pass/fail measurement.")
        ref_lum = max((b.lum for b in blobs), default=1e-3)
        px_per_m = None
        roi = tuple(vehicle_box) if vehicle_box is not None else (0, 0, size[1], size[0])
        rear_width_px = roi[2]
    else:
        ref_lum = plate.lum
        px_per_m = plate.px_per_m
        if vehicle_box is not None:
            roi = tuple(int(v) for v in vehicle_box)
            rear_width_px = roi[2]
        else:
            roi, rear_width_px = _rear_roi(plate, blobs, f_u8.shape, vehicle_class)
        if plate.clipped > 0.02:
            warnings.append(f"The plate is saturated in {plate.clipped:.0%} of its pixels, so tape will read "
                            "too bright. Shoot again with lower exposure or an exposure bracket.")
        if plate.confidence < 0.5 and plate.source == "auto":
            warnings.append("Plate found with low confidence: check the blue box.")
    if not calib["calibrated"] and not unusable:
        warnings.append("Uses published values for genuine tape, not yet calibrated on field samples.")

    lamps = []
    lamp_score = None
    if nf_lin is not None and engine_running:
        rx, ry, rw, rh = roi
        pad = int(0.15 * rw)
        lamp_roi = (rx - pad, ry, rw + 2 * pad, rh)
        lamps = [l for l in find_lamps(nf_lin, nf_u8) if _overlap(l["box"], lamp_roi)]
        cx = rx + rw / 2
        left = [l for l in lamps if l["cx"] < cx]
        right = [l for l in lamps if l["cx"] >= cx]
        if left and right:
            bl = max(l["brightness"] for l in left)
            br = max(l["brightness"] for l in right)
            lamp_score = 1.0
            if max(bl, br) > 3 * max(min(bl, br), 1e-6):
                lamp_score = 0.75
                reasons.append("Left and right tail lamps differ more than threefold in brightness.")
        elif left or right:
            lamp_score = 0.5
            reasons.append(f"Only the {'left' if left else 'right'} tail lamp is lit.")
        else:
            lamp_score = 0.0
            reasons.append("No tail lamp is lit.")

    # Tape and reflectors inside the rear region.
    rx, ry, rw, rh = roi
    segs = []
    pbox = None
    if plate is not None:
        ppx, ppy, ppw, pph = plate.box
        pbox = (ppx - 0.1 * ppw, ppy - 0.15 * pph, 1.2 * ppw, 1.3 * pph)
    for b in blobs:
        if b.role == "plate":
            continue
        if not (rx <= b.cx <= rx + rw and ry <= b.cy <= ry + rh):
            continue
        if pbox is not None and pbox[0] <= b.cx <= pbox[0] + pbox[2] and pbox[1] <= b.cy <= pbox[1] + pbox[3]:
            b.role = "noise"
            b.notes.append("inside the plate (letter counter)")
            continue
        if b.lum < 0.01 * ref_lum:
            b.role = "noise"
            continue
        if any(_overlap(b.box(), l["box"]) for l in lamps):
            b.role = "noise"
            b.notes.append("overlaps a lit lamp")
            continue
        b.role = "tape" if b.elong >= 2.5 else "reflector"
        ratio = b.lum / ref_lum
        b.quality = float(min(1.0, ratio / expected.get(b.colour, 1.0))) if plate else None
        segs.append(b)

    for b in segs:
        if b.quality is not None and b.quality < config.FAKE_SHARE:
            b.notes.append("weak: likely fake or worn")

    # Effective coverage: each column of the rear counts the best quality covering it.
    cover = np.zeros(max(1, rw), np.float32)
    raw = np.zeros(max(1, rw), bool)
    for b in segs:
        if b.role != "tape":
            continue
        a, z = max(0, b.x - rx), min(rw, b.x + b.w - rx)
        if z > a:
            q = 1.0 if b.quality is None else b.quality
            cover[a:z] = np.maximum(cover[a:z], q)
            raw[a:z] = True
    # Segmented or chequered tape has short gaps; the rule counts the run, so
    # gaps under 10 cm are bridged, at the quality of the weaker neighbour.
    gap = int(0.10 * px_per_m) if px_per_m else 0
    if gap > 0 and raw.any():
        idx = np.flatnonzero(raw)
        for a, z in zip(idx[:-1], idx[1:]):
            if 1 < z - a <= gap:
                cover[a + 1:z] = min(cover[a], cover[z])
                raw[a + 1:z] = True
    eff_cover = float(cover.sum() / max(1, rw))
    raw_cover = float(raw.mean())

    req_cover = spec["required_cover"]
    req_refl = spec["required_reflectors"]
    e_parts = []
    if req_cover > 0:
        e_parts.append(min(1.0, eff_cover / req_cover))
    refl_q = []
    if req_refl > 0 and plate is not None:
        plate_area = plate.box[2] * plate.box[3]
        refl = [b for b in segs if b.colour == "red" and b.area >= config.REFLECTOR_MIN_PLATE_AREAS * plate_area]
        refl_q = sorted((b.quality or 0 for b in refl), reverse=True)[:req_refl]
        e_parts.append(min(1.0, sum(refl_q) / req_refl))
    E = max(e_parts) if e_parts else 0.0

    qualities = [b.quality for b in segs if b.quality is not None]
    q_med = float(np.median(qualities)) if qualities else 0.0

    # Plain-language reasons.
    if plate is not None:
        if req_cover > 0:
            if raw_cover < 0.05:
                reasons.insert(0, "No reflective tape found on the rear.")
            elif raw_cover < req_cover - 0.02:
                reasons.insert(0, f"Rear tape covers {raw_cover:.0%} of the rear width; at least "
                                  f"{req_cover:.0%} is needed.")
        weak = [b for b in segs if b.quality is not None and b.quality < config.FAKE_SHARE]
        if weak:
            share = float(np.median([b.quality for b in weak]))
            colour = max(set(b.colour for b in weak), key=[b.colour for b in weak].count)
            reasons.insert(0, f"{colour.capitalize()} tape returns only {share:.0%} of the light genuine tape "
                              "should, measured against this vehicle's own plate: likely fake or worn.")
        if req_refl > 0 and len(refl_q) < req_refl and (req_cover == 0 or eff_cover < req_cover):
            reasons.append(f"Found {len(refl_q)} of {req_refl} required red rear reflectors.")
        if segs and req_cover > 0 and all(b.colour == "white" for b in segs if b.role == "tape"):
            reasons.append("Rear tape is white; rear marking should be red.")
        strips = painted_red_strips(f_lin, labels > 0, roi, ref_lum)
    else:
        strips = []
    if strips:
        reasons.append(f"{len(strips)} red strip(s) look red but do not reflect: paint or non-reflective tape.")

    if lamp_score is None:
        score = 100.0 * E
    else:
        score = 100.0 * (0.8 * E + 0.2 * lamp_score)
    verdict = _verdict(score) if plate is not None else "RETAKE" if unusable else "NO RULER"
    if unusable:
        reasons = [unusable]
    if verdict == "PASS" and not reasons:
        reasons.append("Tape coverage and brightness meet the rule against this vehicle's plate.")

    # Light returned versus a compliant rear, and the seeing distance it implies.
    seeing = None
    if plate is not None:
        tape_h_px = 0.05 * px_per_m
        if req_cover > 0:
            need = req_cover * rear_width_px * tape_h_px * expected["red"] * ref_lum
        else:
            need = req_refl * config.REFLECTOR_MIN_PLATE_AREAS * plate.box[2] * plate.box[3] * expected["red"] * ref_lum
        got = sum(b.area * b.lum for b in segs)
        q = float(min(4.0, got / max(need, 1e-9)))
        rel = q ** 0.25
        metres = max(config.SEEING_DARK_M, config.SEEING_COMPLIANT_M * rel) if q > 0 else config.SEEING_DARK_M
        seeing = {"light_vs_compliant": round(q, 3), "distance_vs_compliant": round(rel, 3),
                  "est_seeing_m": round(metres, 1),
                  "note": "Seeing distance scales with the fourth root of returned light. Metres use the "
                          "ASSUMPTION that a compliant rear is seen at "
                          f"{config.SEEING_COMPLIANT_M:.0f} m on low beam."}

    result = {
        "verdict": verdict,
        "score": round(score, 1) if plate is not None else None,
        "relative_score": round(score, 1),
        "vehicle_class": vehicle_class,
        "engine_running": engine_running,
        "components": {"effective_cover": round(eff_cover, 3), "raw_cover": round(raw_cover, 3),
                       "required_cover": req_cover, "required_reflectors": req_refl,
                       "reflector_quality": [round(q, 3) for q in refl_q],
                       "E": round(E, 3), "lamps": lamp_score, "median_quality": round(q_med, 3)},
        "plate": None if plate is None else plate.as_dict(),
        "segments": [b.as_dict() for b in segs],
        "lamps": lamps,
        "painted_strips": strips,
        "roi": list(roi),
        "seeing": seeing,
        "reasons": reasons,
        "warnings": warnings,
        "calibration": {"calibrated": calib["calibrated"], "source": calib["source"],
                        "expected_ratio": expected},
        "frame": {"size": [size[1], size[0]], "bracket_used": pick, "noflash_shift_px": [round(s, 1) for s in shift],
                  "threshold": round(thr, 5)},
        "ms": round((time.perf_counter() - t0) * 1000),
    }
    if annotate:
        from .annotate import draw_report
        result["_annotated"] = draw_report(f_u8, result)
    return result
