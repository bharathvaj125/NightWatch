"""Render the 55-second NightProof explainer (MP4, H.264, 1280x720, silent).

    python scripts/make_explainer.py            # writes data/demo/nightproof_explainer.mp4 + poster
    python scripts/make_explainer.py --preview  # writes a few stills to results/explainer_stills/

Every number on screen comes from the same formulas the app uses
(nightproof.speed.physics, the q^1/4 seeing distance, the tape/plate ratio), and the
map scene uses the demo ledger's stretches. Needs `pip install imageio-ffmpeg` for the encoder.
It also re-encodes the patrol demo clip to H.264 so browsers can play it.
"""
from __future__ import annotations

import argparse
import math
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from nightproof import config  # noqa: E402
from nightproof.speed import physics  # noqa: E402

W, H, FPS = 1280, 720, 30
FONT_DIR = Path("C:/Windows/Fonts")
AMBER, RED, GREEN, WARN, TEXT, MUTED, CYAN = (255, 176, 32), (255, 59, 59), (60, 207, 110), (245, 165, 36), (230, 237, 243), (139, 152, 168), (53, 224, 255)


def font(size, weight="regular"):
    names = {"bold": ["segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"],
             "light": ["segoeuil.ttf", "segoeui.ttf", "DejaVuSans.ttf"],
             "regular": ["segoeui.ttf", "arial.ttf", "DejaVuSans.ttf"],
             "mono": ["consolab.ttf", "cour.ttf", "DejaVuSansMono-Bold.ttf"]}[weight]
    for n in names:
        for d in (FONT_DIR, Path("/usr/share/fonts/truetype/dejavu")):
            if (d / n).exists():
                return ImageFont.truetype(str(d / n), size)
    return ImageFont.load_default()


F = {k: font(*k) for k in [(84, "bold"), (60, "bold"), (44, "bold"), (34, "bold"), (28, "bold"), (24, "bold"), (20, "bold"),
                           (30, "light"), (24, "regular"), (20, "regular"), (17, "regular"), (16, "mono"), (22, "mono")]}


def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def ease(t):
    t = clamp(t)
    return 1 - (1 - t) ** 3


def seg(t, a, b):
    """0..1 progress of t through [a, b]."""
    return clamp((t - a) / (b - a)) if b > a else float(t >= a)


def see_dist(q):
    return max(55.0, 250 * q ** 0.25)


class Frame:
    """An RGBA canvas plus a glow layer that is blurred and added on top."""

    def __init__(self, bg=(4, 6, 10)):
        self.img = Image.new("RGB", (W, H), bg)  # RGB target so RGBA fills blend
        self.d = ImageDraw.Draw(self.img, "RGBA")
        self.glow = Image.new("RGB", (W, H), (0, 0, 0))
        self.g = ImageDraw.Draw(self.glow)

    def text(self, xy, s, f, fill=TEXT, alpha=1.0, anchor="la", glow=None):
        if alpha <= 0:
            return
        self.d.text(xy, s, font=F[f], fill=fill + (int(255 * clamp(alpha)),), anchor=anchor)
        if glow:
            self.g.text(xy, s, font=F[f], fill=tuple(int(c * alpha) for c in glow), anchor=anchor)

    def done(self, fade=1.0):
        base = np.asarray(self.img.convert("RGB")).astype(np.float32)
        gl = np.asarray(self.glow).astype(np.float32)
        if gl.any():
            base += 1.4 * cv2.GaussianBlur(gl, (0, 0), 9) + 0.6 * cv2.GaussianBlur(gl, (0, 0), 26)
        base *= fade
        return np.clip(base, 0, 255).astype(np.uint8)


# ------------------------------------------------------------------ night road (driver's view)
STARS = np.random.default_rng(3).random((140, 4))


def road(fr: Frame, x0, x1, z, q, travel, t, label=None, labcol=TEXT):
    """Draw the driver's view into the horizontal band x0..x1 (full height)."""
    w = x1 - x0
    f, cx, hy, cam_h = w * 0.95, x0 + w / 2, H * 0.47, 1.25
    P = lambda x, y, zz: (cx + f * x / zz, hy + f * (cam_h - y) / zz)
    d = fr.d
    for i in range(int(hy)):
        k = i / hy
        d.line([(x0, i), (x1, i)], fill=(int(2 + 10 * k), int(4 + 14 * k), int(10 + 24 * k), 255))
    for sx, sy, r, ph in STARS:
        a = 0.3 + 0.3 * math.sin(t * 1.3 + ph * 6)
        d.point((x0 + sx * w, sy * hy * 0.95), fill=(207, 224, 255, int(255 * a)))
    d.rectangle([x0, hy, x1, H], fill=(6, 8, 10, 255))
    L, R = -2.3, 5.2
    poly = [P(L, 0, 1.6), P(R, 0, 1.6), P(R, 0, 3000), P(L, 0, 3000)]
    d.polygon(poly, fill=(16, 18, 22, 255))
    # low-beam pool
    px, py = P(0.2, 0, 16)
    for k in range(10, 0, -1):
        rx, ry = w * 0.055 * k, w * 0.016 * k
        d.ellipse([px - rx, py - ry, px + rx, py + ry], fill=(255, 238, 200, 6))

    def quad(xa, xb, za, zb, col, al):
        if zb < 1.6:
            return
        za = max(za, 1.6)
        d.polygon([P(xa, 0, za), P(xb, 0, za), P(xb, 0, zb), P(xa, 0, zb)], fill=col + (int(255 * clamp(al)),))

    lit = lambda zz: clamp((38 / zz) ** 2, 0.02, 0.9)
    zz = 1.6
    while zz < 260:
        quad(L + 0.15, L + 0.3, zz, zz * 1.08, (232, 232, 232), lit(zz))
        quad(R - 0.3, R - 0.15, zz, zz * 1.08, (232, 232, 232), lit(zz) * 0.8)
        zz *= 1.08
    ph = travel % 9
    for k in range(40):
        za = k * 9 - ph + 2
        quad(1.62, 1.78, za, za + 3, (240, 240, 240), lit(za + 1.5))
    ph2 = travel % 18
    for k in range(1, 30):
        zz = k * 18 - ph2
        if zz < 3:
            continue
        I = (110 / zz) ** 4
        if I < 0.02:
            continue
        sx, sy = P(1.7, 0.02, zz)
        r = max(1.0, f * 0.08 / zz)
        col = (255, 176, 32, int(255 * clamp(I)))
        d.rectangle([sx - r, sy - r / 2, sx + r, sy + r / 2], fill=col)
        fr.g.rectangle([sx - r, sy - r / 2, sx + r, sy + r / 2], fill=tuple(int(c * clamp(I) * 0.5) for c in AMBER))
    truck(fr, P, f, z, q)
    # bonnet
    d.polygon([(x0, H), (x0, H * 0.93), (cx, H * 0.88), (x1, H * 0.93), (x1, H)], fill=(2, 3, 4, 255))
    if label:
        fr.text((x0 + 24, 24), label, (24, "bold"), labcol)


def truck(fr: Frame, P, f, z, q):
    d = fr.d

    def box(xa, xb, ya, yb, zz=z):
        (a, b), (c, e) = P(xa, yb, zz), P(xb, ya, zz)
        return [a, b, c, e]

    body = clamp((55 / z) ** 2 * 0.32, 0, 0.55)
    sh = lambda r, g, b: (int(r * body + 8), int(g * body + 9), int(b * body + 11), 255)
    for sx in (-1.12, 0.72):
        d.rectangle(box(sx, sx + 0.4, 0, 0.95, z + 0.6), fill=(0, 0, 0, 255))
    d.rectangle(box(-1.25, 1.25, 1.05, 3.7), fill=sh(150, 120, 70))
    d.rectangle(box(-1.0, 1.0, 0.7, 1.05), fill=sh(60, 60, 60))
    d.rectangle(box(-1.18, 1.18, 0.45, 0.66), fill=sh(40, 40, 40))
    tape_i, plate_i = q * (250 / z) ** 4, (250 / z) ** 4

    def strip(xa, xb, ya, yb, red, I):
        al = clamp(I)
        if al < 0.01:
            return
        col = (255, 48, 48) if red else (255, 253, 245)
        b = box(xa, xb, ya, yb)
        d.rectangle(b, fill=col + (int(255 * al),))
        if I > 1:
            gk = clamp(math.log(I) / 4, 0, 1)
            fr.g.rectangle(b, fill=tuple(int(c * gk) for c in ((255, 40, 40) if red else (255, 255, 255))))

    for i in range(10):
        x = -1.15 + i * 0.23
        strip(x, x + 0.23, 0.48, 0.63, i % 2 == 0, tape_i)
    for i in range(8):
        y = 1.15 + i * 0.3
        strip(-1.25, -1.12, y, y + 0.3, i % 2 == 0, tape_i)
        strip(1.12, 1.25, y, y + 0.3, i % 2 == 1, tape_i)
    for i in range(10):
        x = -1.25 + i * 0.25
        strip(x, x + 0.25, 3.56, 3.66, i % 2 == 1, tape_i)
    pb = box(-0.26, 0.26, 0.73, 0.98)
    d.rectangle(pb, fill=(255, 207, 46, int(255 * clamp(plate_i * 0.9))))
    if plate_i > 1:
        fr.g.rectangle(pb, fill=(110, 90, 20))
    if pb[2] - pb[0] > 60:
        fs = max(8, int((pb[2] - pb[0]) / 8.2))
        d.text(((pb[0] + pb[2]) / 2, (pb[1] + pb[3]) / 2), "TN 09 BX 4417", font=font(fs, "mono"), fill=(17, 17, 17, 255), anchor="mm")


# ------------------------------------------------------------------ scenes
def s_intro(t, dur):
    fr = Frame()
    a1, a2, a3 = ease(seg(t, 0.3, 1.3)), ease(seg(t, 2.0, 3.0)), ease(seg(t, 3.6, 4.6))
    fr.text((W / 2, 250 - 20 * (1 - a1)), "A truck breaks down on a highway at night.", (44, "bold"), TEXT, a1, "mm")
    fr.text((W / 2, 320 - 20 * (1 - a2)), "Its lamps are off. Its engine is off.", (30, "light"), MUTED, a2, "mm")
    fr.text((W / 2, 420 - 20 * (1 - a3)), "The only thing you will see is its tape.", (44, "bold"), (255, 255, 255), a3, "mm", glow=RED)
    return fr


def s_road(t, dur):
    fr = Frame()
    v = 80
    need = physics.stopping_distance(v)
    z = 330 - 26 * t
    travel = 26 * t
    road(fr, 0, W / 2, z, 1.0, travel, t, "GENUINE TAPE", GREEN)
    road(fr, W / 2, W, z, 0.03, travel, t, "FAKE TAPE  (3% of genuine)", RED)
    fr.d.rectangle([W / 2 - 1, 0, W / 2 + 1, H], fill=(0, 0, 0, 255))
    for x0, q in ((0, 1.0), (W / 2, 0.03)):
        see = see_dist(q)
        seen = z <= see
        fr.text((x0 + 24, 62), f"truck {max(0, z):.0f} m ahead", (22, "mono"), TEXT)
        if seen:
            k = ease(seg(see - z, 0, 12))
            ok = see >= need
            col = GREEN if ok else RED
            msg = f"SEEN AT {see:.0f} m" + ("  ·  CAN STOP" if ok else f"  ·  NEEDS {need:.0f} m")
            fr.text((x0 + W / 4, H - 120), msg, (28, "bold"), col, k, "mm", glow=col)
    fr.text((W / 2, H - 50), f"Stopping from {v} km/h at night: {need:.0f} m (IRC, 2.5 s reaction)", (20, "regular"), MUTED, ease(seg(t, 1, 2)), "mm")
    return fr


def gauge(fr, cx, cy, r, val, col, alpha=1.0):
    fr.d.arc([cx - r, cy - r, cx + r, cy + r], 0, 360, fill=(24, 32, 43, int(255 * alpha)), width=14)
    if val > 0:
        fr.d.arc([cx - r, cy - r, cx + r, cy + r], -90, -90 + 360 * val / 100, fill=col + (int(255 * alpha),), width=14)
        fr.g.arc([cx - r, cy - r, cx + r, cy + r], -90, -90 + 360 * val / 100, fill=tuple(int(c * 0.5 * alpha) for c in col), width=14)
    fr.text((cx, cy - 8), f"{val:.0f}", (60, "bold"), TEXT, alpha, "mm")
    verdict = "PASS" if val >= 70 else "WARN" if val >= 40 else "FAIL"
    vc = GREEN if val >= 70 else WARN if val >= 40 else RED
    fr.text((cx, cy + 42), verdict, (20, "bold"), vc, alpha, "mm")


def rear_closeup(fr, ox, oy, u, kind, e, show_boxes):
    d = fr.d
    R = lambda xa, xb, ya, yb: [ox + xa * u, oy - yb * u, ox + xb * u, oy - ya * u]
    exp_red = config.DEFAULT_EXPECTED_RATIO["red"]
    k = {"genuine": 1.0, "fake": 0.07}[kind]
    plate = min(255, 300 * e)
    tape = min(255, 300 * e * exp_red * k)
    body = int(26 + 40 * e)
    d.rectangle(R(-1.25, 1.25, 1.05, 3.3), fill=(int(body * 1.2), body, int(body * 0.7), 255))
    d.rectangle(R(-1.0, 1.0, 0.7, 1.05), fill=(body // 2,) * 3 + (255,))
    d.rectangle(R(-1.1, -0.7, 0.05, 0.95), fill=(5, 5, 5, 255))
    d.rectangle(R(0.7, 1.1, 0.05, 0.95), fill=(5, 5, 5, 255))
    d.rectangle(R(-1.18, 1.18, 0.45, 0.66), fill=(int(body * 0.4),) * 3 + (255,))
    ra = tape / 255
    wa = min(1.0, tape / exp_red * 0.95 / 255) * k
    boxes = []

    def strip(xa, xb, ya, yb, red):
        b = R(xa, xb, ya, yb)
        if red:
            d.rectangle(b, fill=(255, int(40 + 50 * ra), int(40 + 40 * ra), int(255 * (0.15 + 0.85 * ra))))
            fr.g.rectangle(b, fill=(int(160 * ra * k), 0, 0))
        else:
            d.rectangle(b, fill=(255, 255, 250, int(255 * (0.1 + 0.9 * wa))))
            fr.g.rectangle(b, fill=(int(90 * wa),) * 3)

    for i in range(10):
        x = -1.15 + i * 0.23
        strip(x, x + 0.23, 0.48, 0.63, i % 2 == 0)
    for i in range(7):
        y = 1.15 + i * 0.3
        strip(-1.25, -1.12, y, y + 0.3, i % 2 == 0)
        strip(1.12, 1.25, y, y + 0.3, i % 2 == 1)
    boxes += [R(-1.15, 1.15, 0.48, 0.63), R(-1.25, -1.12, 1.15, 3.25), R(1.12, 1.25, 1.15, 3.25)]
    pa = plate / 255
    pb = R(-0.3, 0.3, 0.72, 0.98)
    d.rectangle(pb, fill=(int(80 + 175 * pa), int(60 + 150 * pa), int(10 + 30 * pa), 255))
    fr.g.rectangle(pb, fill=(int(100 * pa), int(80 * pa), 10))
    d.text(((pb[0] + pb[2]) / 2, (pb[1] + pb[3]) / 2), "TN 09 BX 4417", font=font(int((pb[2] - pb[0]) / 8.2), "mono"), fill=(17, 17, 17, 255), anchor="mm")
    quality = clamp(tape / plate / exp_red)
    if show_boxes > 0:
        a = int(255 * show_boxes)
        d.rectangle([pb[0] - 6, pb[1] - 6, pb[2] + 6, pb[3] + 6], outline=CYAN + (a,), width=3)
        d.text((pb[0] - 6, pb[1] - 12), "PLATE = RULER", font=F[(20, "bold")], fill=CYAN + (a,), anchor="lb")
        col = GREEN if quality >= .7 else WARN if quality >= .4 else RED
        for b in boxes:
            d.rectangle([b[0] - 4, b[1] - 4, b[2] + 4, b[3] + 4], outline=col + (a,), width=3)
        d.text((boxes[1][0] - 4, boxes[1][1] - 10), f"TAPE {quality * 100:.0f}% OF EXPECTED", font=F[(20, "bold")], fill=col + (a,), anchor="lb")
    return plate, tape, quality


def s_ruler(t, dur):
    fr = Frame((3, 4, 6))
    kind = "genuine" if t < 6.2 else "fake"
    tt = t if kind == "genuine" else t - 6.2
    e = 0.55 + 0.25 * math.sin(t * 0.9) if tt > 2.8 else 0.55
    show = ease(seg(tt, 2.2, 2.6))
    plate, tape, qual = rear_closeup(fr, 380, H - 40, 160, kind, e, show)
    # flash and scan
    fl = clamp(1 - seg(tt, 0.6, 1.1)) if tt >= 0.6 else 0
    scan = seg(tt, 1.0, 2.2)
    if 0 < scan < 1:
        y = 60 + scan * (H - 100)
        fr.d.rectangle([0, y, 760, y + 2], fill=CYAN + (255,))
        fr.g.rectangle([0, y - 6, 760, y + 6], fill=(10, 60, 70))
    # right panel
    x = 800
    fr.text((x, 70), "The number plate is the ruler.", (34, "bold"), TEXT, ease(seg(t, 0, .6)))
    fr.text((x, 118), "Plate and tape are both retro-reflective film.", (20, "regular"), MUTED, ease(seg(t, .2, .8)))
    fr.text((x, 144), "Flash and distance change both. The ratio stays.", (20, "regular"), MUTED, ease(seg(t, .4, 1)))
    for i, (lab, val, col) in enumerate((("Plate", plate, (244, 241, 208)), ("Tape", tape, RED))):
        y = 200 + i * 40
        fr.text((x, y), lab, (20, "regular"), MUTED)
        fr.d.rounded_rectangle([x + 70, y + 4, x + 400, y + 20], 8, fill=(24, 32, 43, 255))
        fr.d.rounded_rectangle([x + 70, y + 4, x + 70 + max(16, 330 * val / 255), y + 20], 8, fill=col + (255,))
        fr.text((x + 440, y), f"{val:.0f}", (20, "bold"), TEXT, anchor="ra")
    fr.text((x, 290), f"tape ÷ plate = {tape / plate:.3f}   (genuine red ≈ 0.27)", (16, "mono"), TEXT, show)
    gauge(fr, x + 220, 470, 105, 100 * qual * show, GREEN if qual >= .7 else WARN if qual >= .4 else RED, max(show, 0.25))
    if fl > 0:
        fr.d.rectangle([0, 0, 760, H], fill=(255, 255, 255, int(255 * fl)))
    lab = "GENUINE TAPE" if kind == "genuine" else "FAKE TAPE"
    fr.text((30, 30), lab, (24, "bold"), GREEN if kind == "genuine" else RED)
    return fr


STEPS = [("Flash check", "Two phone photos. Tape vs plate", "gives a 0-100 score."),
         ("Patrol camera", "A patrol dashcam flags trucks", "stopped with dark tape."),
         ("Ride along", "A phone on a bus logs humps", "and potholes → safe speeds."),
         ("Proof ledger", "Signed, routed to the owner,", "closed only by a re-check.")]


def s_loop(t, dur):
    fr = Frame((6, 9, 14))
    fr.text((W / 2, 90), "From one photo to a road that is provably safer", (34, "bold"), TEXT, ease(seg(t, 0, .7)), "mm")
    xs = [W * (i + 0.5) / 4 for i in range(4)]
    prog = ease(seg(t, 0.6, 5.0))
    x_end = xs[0] + (xs[-1] - xs[0]) * prog
    for x in np.arange(xs[0], x_end, 22):
        off = (t * 40) % 22
        fr.d.line([(x + off, 300), (min(x + off + 10, x_end), 300)], fill=AMBER + (200,), width=3)
    for i, (title, l1, l2) in enumerate(STEPS):
        a = ease(seg(t, 0.6 + i * 1.1, 1.3 + i * 1.1))
        if a <= 0:
            continue
        x, y = xs[i], 300 - 18 * (1 - a)
        r = 46 * (0.6 + 0.4 * a)
        fr.d.ellipse([x - r, y - r, x + r, y + r], fill=(26, 20, 8, 255), outline=AMBER + (int(255 * a),), width=3)
        fr.g.ellipse([x - r, y - r, x + r, y + r], outline=tuple(int(c * .5 * a) for c in AMBER), width=6)
        fr.text((x, y), str(i + 1), (44, "bold"), AMBER, a, "mm")
        fr.text((x, y + 85), title, (28, "bold"), TEXT, a, "mm")
        fr.text((x, y + 125), l1, (20, "regular"), MUTED, a, "mm")
        fr.text((x, y + 152), l2, (20, "regular"), MUTED, a, "mm")
    fr.text((W / 2, H - 70), "Phones and dashcams people already have. No new hardware.", (24, "regular"), AMBER, ease(seg(t, 5.2, 6)), "mm")
    return fr


def load_map():
    import tempfile
    from nightproof.demo import seed_demo
    from nightproof.ledger.db import Ledger
    from nightproof.speed import compute_stretches
    db = Path(tempfile.mkdtemp()) / "explainer.db"
    led = Ledger(db)
    seed_demo(led, verbose=False)
    from nightproof.demo import PATROL_ROUTE
    route = led.route(PATROL_ROUTE)
    hz = led.hazards(route_id=PATROL_ROUTE, limit=10000)
    now = [h for h in hz if h["status"] not in ("closed", "rejected")]
    today = compute_stretches(route, now, vehicle="goods")
    fixed = compute_stretches(route, [h for h in now if h["kind"] == "hump"], vehicle="goods")
    pts = np.array([p for s in today for p in s["line"]])
    return today, fixed, now, pts


def s_map(t, dur, data):
    today, fixed, hz, pts = data
    fr = Frame((7, 10, 15))
    lat0, lat1, lon0, lon1 = pts[:, 0].min(), pts[:, 0].max(), pts[:, 1].min(), pts[:, 1].max()
    k = math.cos(math.radians((lat0 + lat1) / 2))
    sx = (W * 0.55) / ((lon1 - lon0) * k)
    sy = (H - 160) / (lat1 - lat0)
    s = min(sx, sy)
    ox, oy = 90 + (W * 0.55 - (lon1 - lon0) * k * s) / 2, 90
    to = lambda la, lo: (ox + (lo - lon0) * k * s, oy + (lat1 - la) * s)
    col = {"red": RED, "amber": WARN, "green": GREEN}
    draw_p = ease(seg(t, 0.3, 3.0))
    morph = ease(seg(t, 5.2, 6.4))
    n = len(today)
    for i, (a, b) in enumerate(zip(today, fixed)):
        if i / n > draw_p:
            break
        ca, cb = np.array(col.get(a["status"], MUTED)), np.array(col.get(b["status"], MUTED))
        c = tuple(int(v) for v in ca + (cb - ca) * morph)
        line = [to(*p) for p in a["line"]]
        fr.d.line(line, fill=c + (255,), width=7, joint="curve")
        if a["status"] == "red" and morph < 1:
            fr.g.line(line, fill=tuple(int(v * 0.35 * (1 - morph)) for v in RED), width=9)
    pulse = 0.5 + 0.5 * math.sin(t * 5)
    for h in hz:
        if h["kind"] != "dark_vehicle" or draw_p < 1:
            continue
        x, y = to(h["lat"], h["lon"])
        r = 8 + 16 * ((t * 0.8) % 1)
        a = 1 - (t * 0.8) % 1
        if morph < 1:
            fr.d.ellipse([x - r, y - r, x + r, y + r], outline=RED + (int(255 * a * (1 - morph)),), width=3)
            fr.d.ellipse([x - 7, y - 7, x + 7, y + 7], fill=RED + (int(255 * (1 - morph)),))
            fr.g.ellipse([x - 9, y - 9, x + 9, y + 9], fill=(int(120 * pulse), 0, 0))
    red_a = sum(s["status"] == "red" for s in today)
    red_b = sum(s["status"] == "red" for s in fixed)
    x = W * 0.68
    fr.text((x, 110), "NH-48, Chennai to Krishnagiri", (34, "bold"), TEXT, ease(seg(t, 0, .6)))
    fr.text((x, 158), "Safe speed for a loaded truck at night,", (20, "regular"), MUTED, ease(seg(t, .2, .8)))
    fr.text((x, 184), "every 200 m, from the ledger's evidence.", (20, "regular"), MUTED, ease(seg(t, .2, .8)))
    shown = red_a + (red_b - red_a) * morph
    fr.text((x, 300), f"{shown:.0f}", (84, "bold"), RED if morph < .5 else GREEN, ease(seg(t, 1, 2)), glow=(RED if morph < .5 else GREEN))
    fr.text((x, 400), "red stretches (safe speed >10 km/h", (20, "regular"), MUTED, ease(seg(t, 1, 2)))
    fr.text((x, 426), "below the posted limit)", (20, "regular"), MUTED, ease(seg(t, 1, 2)))
    fr.text((x, 500), "Today" if morph < .5 else "After the open items are fixed", (24, "bold"), TEXT, 1)
    fr.text((x, 532), "and re-checked (projection)", (20, "regular"), MUTED, morph)
    fr.text((40, H - 40), "Demo data: synthetic drives and scenes on real Tamil Nadu highway geometry (OpenStreetMap).", (17, "regular"), MUTED, 0.9)
    return fr


def s_end(t, dur):
    fr = Frame()
    a = ease(seg(t, 0.2, 1.2))
    cx, cy, r = W / 2, 250, 54 * a + 1
    fr.d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=AMBER + (255,), width=5)
    fr.d.pieslice([cx - r, cy - r, cx + r, cy + r], 90, 270, fill=AMBER + (255,))
    fr.g.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(120, 80, 10), width=10)
    fr.text((W / 2, 370), "NightProof", (84, "bold"), TEXT, a, "mm")
    fr.text((W / 2, 445), "The number plate is the ruler.", (30, "light"), AMBER, ease(seg(t, 0.9, 1.8)), "mm")
    fr.text((W / 2, 540), "Team CATALYX  ·  Road Safety Hackathon 2027  ·  IIT Madras CoERS", (20, "regular"), MUTED, ease(seg(t, 1.6, 2.4)), "mm")
    fr.text((W / 2, 572), "Proof of concept. Scores calibrated on synthetic scenes until field photo pairs are in.", (17, "regular"), MUTED, ease(seg(t, 1.8, 2.6)) * 0.8, "mm")
    return fr


def build(preview=False):
    data = load_map()
    scenes = [(s_intro, 6.0), (s_road, 11.5), (s_ruler, 12.4), (s_loop, 8.0), (lambda t, d: s_map(t, d, data), 9.5), (s_end, 5.5)]
    total = sum(d for _, d in scenes)
    if preview:
        out = ROOT / "results" / "explainer_stills"
        out.mkdir(parents=True, exist_ok=True)
        for i, (fn, d) in enumerate(scenes):
            for frac in (0.35, 0.9):
                Image.fromarray(fn(d * frac, d).done()).save(out / f"s{i}_{int(frac * 100)}.jpg", quality=88)
        print("stills in", out)
        return
    import imageio_ffmpeg
    path = ROOT / "data" / "demo" / "nightproof_explainer.mp4"
    w = imageio_ffmpeg.write_frames(str(path), (W, H), fps=FPS, codec="libx264", pix_fmt_out="yuv420p", macro_block_size=8,
                                    output_params=["-crf", "21", "-preset", "medium", "-movflags", "+faststart"])
    w.send(None)
    n = 0
    poster = None
    for fn, d in scenes:
        for i in range(int(round(d * FPS))):
            t = i / FPS
            fade = min(ease(t / 0.45), ease((d - t) / 0.45))
            frame = fn(t, d).done(fade)
            if fn is s_road and poster is None and t >= 8.2:
                poster = frame
            w.send(frame.tobytes())
            n += 1
    w.close()
    Image.fromarray(poster).save(ROOT / "data" / "demo" / "explainer_poster.jpg", quality=88)
    print(f"wrote {path} ({n} frames, {total:.1f} s, {path.stat().st_size / 1e6:.1f} MB)")

    # patrol clip: OpenCV wrote MPEG-4 part 2, which browsers won't play; re-encode to H.264
    src, dst = ROOT / "data" / "demo" / "patrol_demo.mp4", ROOT / "data" / "demo" / "patrol_demo_web.mp4"
    if src.exists():
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-i", str(src), "-an", "-c:v", "libx264",
                        "-crf", "27", "-preset", "medium", "-vf", "scale=960:-2", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(dst)], check=True)
        print(f"wrote {dst} ({dst.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview", action="store_true")
    build(ap.parse_args().preview)
