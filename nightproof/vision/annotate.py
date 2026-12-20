"""Draw the report card on the flash frame."""
from __future__ import annotations

import cv2
import numpy as np

COL = {"PASS": (90, 200, 60), "WARN": (0, 170, 255), "FAIL": (60, 60, 230), "NO RULER": (160, 160, 160), "RETAKE": (160, 160, 160)}


def _q_colour(q):
    if q is None:
        return (200, 200, 200)
    if q >= 0.8:
        return (90, 220, 60)
    if q >= 0.5:
        return (0, 190, 255)
    return (60, 60, 240)


def draw_report(img: np.ndarray, r: dict) -> bytes:
    out = img.copy()
    # Lift the shadows so the scene is visible behind the marks.
    out = cv2.convertScaleAbs(out, alpha=1.0, beta=0)
    h, w = out.shape[:2]
    t = max(1, round(w / 640))
    fs = 0.45 * t

    x, y, rw, rh = r["roi"]
    cv2.rectangle(out, (x, y), (x + rw, y + rh), (230, 230, 230), 1)
    if r["plate"]:
        px, py, pw, ph = r["plate"]["box"]
        cv2.rectangle(out, (px, py), (px + pw, py + ph), (255, 150, 0), 2 * t)
        cv2.putText(out, "PLATE = RULER", (px, max(12, py - 6)), cv2.FONT_HERSHEY_SIMPLEX, fs, (255, 150, 0), t)
    for s in r["segments"]:
        sx, sy, sw, sh = s["box"]
        c = _q_colour(s["quality"])
        cv2.rectangle(out, (sx, sy), (sx + sw, sy + sh), c, 2 * t)
        if s["quality"] is not None:
            cv2.putText(out, f"{s['quality']:.0%}", (sx, sy + sh + int(14 * t)), cv2.FONT_HERSHEY_SIMPLEX,
                        fs, c, t)
    for l in r["lamps"]:
        lx, ly, lw, lh = l["box"]
        cv2.circle(out, (int(l["cx"]), int(l["cy"])), int(max(lw, lh) * 0.8) + 4, (0, 230, 255), t)
    for sx, sy, sw, sh in r["painted_strips"]:
        cv2.rectangle(out, (sx, sy), (sx + sw, sy + sh), (220, 60, 220), t)

    bar = int(64 * t)
    head_img = np.full((bar, w, 3), 20, np.uint8)
    col = COL.get(r["verdict"], (200, 200, 200))
    head = f"{r['verdict']}  {r['score']:.0f}/100" if r["plate"] else r["verdict"]
    cv2.putText(head_img, head, (int(10 * t), int(40 * t)), cv2.FONT_HERSHEY_SIMPLEX, 0.9 * t, col, 2 * t)
    (hw, _), _ = cv2.getTextSize(head, cv2.FONT_HERSHEY_SIMPLEX, 0.9 * t, 2 * t)
    left = int(10 * t) + hw + int(20 * t)
    msg = r["reasons"][0] if r["reasons"] else ""
    words, lines, cur = msg.split(), [], ""
    for wd in words:
        trial = (cur + " " + wd).strip()
        if cv2.getTextSize(trial, cv2.FONT_HERSHEY_SIMPLEX, 0.42 * t, t)[0][0] > w - left - 10:
            lines.append(cur)
            cur = wd
        else:
            cur = trial
    lines.append(cur)
    for i, line in enumerate(lines[:3]):
        cv2.putText(head_img, line, (left, int((20 + 17 * i) * t)), cv2.FONT_HERSHEY_SIMPLEX, 0.42 * t,
                    (235, 235, 235), t)
    out = np.vstack([head_img, out])
    ok, buf = cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, 88])
    return buf.tobytes()
