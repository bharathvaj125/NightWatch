"""Synthetic test scenes, rendered with simple physics.

These exist so the pipeline can be tested and demonstrated before real
night photos are in. They are NOT evidence: every result quoted in the
README must come from data/samples (real photos), never from here.
"""
from __future__ import annotations

import cv2
import numpy as np

from .vision.imageio import to_display

RED = np.array([0.03, 0.03, 1.0], np.float32)      # BGR, retro-reflected colour
WHITE = np.array([1.0, 1.0, 1.0], np.float32)
YELLOW = np.array([0.05, 0.85, 1.0], np.float32)
LUM = lambda c: 0.0722 * c[0] + 0.7152 * c[1] + 0.2126 * c[2]


def rear_scene(tape: str = "genuine", cover: float = 0.9, lamps: str = "both", plate_colour: str = "yellow",
               ratio_red: float = 0.27, seed: int = 0, size=(720, 1280), rear_px: int = 640,
               plate_clip: bool = False, shake=(3, -2), streetlight: bool = True, painted: bool = False):
    """Render a no-flash / flash pair of a truck rear at night.

    tape: genuine | fake (12% of genuine) | worn (35%) | none
    Returns (noflash_u8, flash_u8, truth dict)."""
    rng = np.random.default_rng(seed)
    h, w = size
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    albedo = np.full((h, w, 3), 0.06, np.float32)
    albedo[: int(h * 0.45)] = 0.01
    retro = np.zeros((h, w, 3), np.float32)
    emit = np.zeros((h, w, 3), np.float32)

    ppm = rear_px / 2.45
    cx = w // 2 + int(rng.integers(-40, 40))
    x0, x1 = cx - rear_px // 2, cx + rear_px // 2
    y1 = int(h * 0.82)
    y0 = int(y1 - 2.3 * ppm)
    albedo[max(0, y0):y1, x0:x1] = (0.05, 0.05, 0.055)

    # Number plate: two-line HSRP, 340 x 200 mm, at bumper height.
    pw, ph = int(0.34 * ppm), int(0.20 * ppm)
    px = cx - pw // 2 + int(rng.integers(-30, 30))
    py = y1 - int(0.75 * ppm)
    pcol = YELLOW if plate_colour == "yellow" else WHITE
    plate_strength = 0.62 / LUM(pcol)
    retro[py:py + ph, px:px + pw] = pcol * plate_strength
    chars = np.zeros((h, w), np.uint8)
    fs = ph / 70.0
    cv2.putText(chars, "OD02", (px + int(0.08 * pw), py + int(0.45 * ph)), cv2.FONT_HERSHEY_SIMPLEX, fs, 1, max(1, int(fs * 3)))
    cv2.putText(chars, "AB1234", (px + int(0.04 * pw), py + int(0.9 * ph)), cv2.FONT_HERSHEY_SIMPLEX, fs * 0.8, 1, max(1, int(fs * 2.5)))
    retro[chars > 0] = 0
    albedo[chars > 0] = 0.02

    share = {"genuine": 1.0, "fake": 0.12, "worn": 0.35, "none": 0.0}[tape]
    tape_strength = ratio_red * LUM(pcol) * plate_strength / LUM(RED) * share
    th = max(3, int(0.05 * ppm))
    segs = []
    if share > 0 or painted:
        span = int((x1 - x0) * cover)
        sx = x0 + ((x1 - x0) - span) // 2
        seg_len, gap = int(0.25 * ppm), int(0.04 * ppm)
        bar_y = y1 - int(0.25 * ppm)
        top_y = y0 + int(0.15 * ppm)
        for row_y in (bar_y, top_y):
            x = sx
            while x + 4 < sx + span:
                xe = min(x + seg_len, sx + span)
                if share > 0:
                    retro[row_y:row_y + th, x:xe] = RED * tape_strength
                if painted:
                    albedo[row_y:row_y + th, x:xe] = (0.02, 0.02, 0.35)
                segs.append((x, row_y, xe - x, th))
                x = xe + gap

    lamp_r = max(4, int(0.07 * ppm))
    lamp_pos = [(x0 + int(0.15 * ppm), y1 - int(0.55 * ppm)), (x1 - int(0.15 * ppm), y1 - int(0.55 * ppm))]
    lit = {"both": [0, 1], "left": [0], "right": [1], "none": []}[lamps]
    for i in lit:
        cv2.circle(emit, lamp_pos[i], lamp_r, (0.02, 0.02, 1.4), -1)

    ambient = 0.015 + (0.25 * np.exp(-(((xx - w * 0.12) / 70) ** 2 + ((yy - h * 0.15) / 70) ** 2)) if streetlight else 0)
    if np.isscalar(ambient):
        ambient = np.full((h, w), ambient, np.float32)
    flash = 0.55 * np.exp(-(((xx - w / 2) / (w * 0.9)) ** 2 + ((yy - h / 2) / (h * 0.9)) ** 2))

    base = albedo * ambient[..., None] + emit
    if streetlight:
        base += (0.3 * np.exp(-(((xx - w * 0.12) / 18) ** 2 + ((yy - h * 0.15) / 18) ** 2)))[..., None]
    lit_flash = base + albedo * flash[..., None] * 0.08 + retro * flash[..., None] / 0.55
    gain = 1.6 if plate_clip else 1.0

    def expose(lin):
        noisy = lin * gain + rng.normal(0, 0.0015, lin.shape).astype(np.float32)
        return to_display(np.clip(noisy, 0, 1))

    nf = expose(base)
    fl = expose(lit_flash)
    if shake != (0, 0):
        m = np.float32([[1, 0, shake[0]], [0, 1, shake[1]]])
        nf = cv2.warpAffine(nf, m, (w, h), borderMode=cv2.BORDER_REPLICATE)
    compliant = tape == "genuine" and cover >= 0.8 and not painted
    truth = {"tape": tape, "cover": cover, "lamps": lamps, "plate_box": [px, py, pw, ph],
             "compliant": bool(compliant), "segments": len(segs), "painted": painted}
    return nf, fl, truth


def card_scene(test_share: float = 1.0, seed: int = 0, size=(600, 900)):
    """Reference card (genuine red patch, left) beside a test strip (right)."""
    rng = np.random.default_rng(seed)
    h, w = size
    retro = np.zeros((h, w, 3), np.float32)
    albedo = np.full((h, w, 3), 0.05, np.float32)
    albedo[150:450, 120:780] = 0.02
    retro[220:380, 180:380] = RED * 0.9
    retro[220:380, 520:720] = RED * 0.9 * test_share
    if test_share == 0:
        albedo[220:380, 520:720] = (0.02, 0.02, 0.35)
    base = albedo * 0.01
    fl = base + albedo * 0.04 + retro * 0.6
    f = lambda x: to_display(np.clip(x + rng.normal(0, 0.0015, x.shape).astype(np.float32), 0, 1))
    return f(base), f(fl)


def drive_log(line, humps=(), potholes=(), rough=(), cruise_kmh=60.0, fs=50.0, seed=0, harsh=()):
    """Simulate a phone motion log along a polyline of (lat, lon).

    humps / potholes / harsh: chainages in metres; rough: (start, end, rms m/s^2)."""
    from . import geo
    rng = np.random.default_rng(seed)
    cum = np.array(geo.cumulative(line))
    lats = np.array([p[0] for p in line])
    lons = np.array([p[1] for p in line])
    total = cum[-1]

    def target(ch):
        v = cruise_kmh
        for hc in list(humps) + list(harsh):
            d = hc - ch
            if -15 < d < 160:
                v = min(v, 20 + max(0, d - 10) * (cruise_kmh - 20) / 150 if d >= 0 else 20 + (-d) * 2)
        return v

    t, ch, v = [0.0], [0.0], [cruise_kmh / 3.6]
    while ch[-1] < total - 1:
        vt = target(ch[-1]) / 3.6
        dv = np.clip(vt - v[-1], -2.5 / fs, 1.2 / fs)
        v.append(max(1.0, v[-1] + dv))
        ch.append(ch[-1] + v[-1] / fs)
        t.append(t[-1] + 1 / fs)
    t, ch, v = np.array(t), np.array(ch), np.array(v)
    sigma = np.full(len(t), 0.25)
    for a, b, rms in rough:
        sigma[(ch >= a) & (ch < b)] = rms
    vert = rng.normal(0, 1, len(t)) * sigma

    def pulse(c0, amp_g, width_s):
        k = int(np.searchsorted(ch, c0))
        n = max(2, int(width_s * fs))
        if k + n < len(vert):
            vert[k:k + n] += amp_g * 9.81 * np.sin(np.linspace(0, np.pi, n))

    for hc in humps:
        pulse(hc, 0.42, 0.25)
        pulse(hc + 2.6, 0.35, 0.25)
    for hc in harsh:
        pulse(hc, 0.85, 0.18)
        pulse(hc + 2.6, 0.75, 0.18)
    for pc in potholes:
        pulse(pc, -0.75, 0.12)
    tilt = np.array([0.25, 0.55, 0.80])
    tilt = tilt / np.linalg.norm(tilt)
    acc = (9.81 + vert)[:, None] * tilt[None, :] + rng.normal(0, 0.05, (len(t), 3))
    return {"t": t, "fs": fs, "ax": acc[:, 0], "ay": acc[:, 1], "az": acc[:, 2],
            "lat": np.interp(ch, cum, lats), "lon": np.interp(ch, cum, lons), "speed": v, "chainage": ch}


def patrol_frames(duration_s=33.0, fps=10.0, ego_kmh=60.0, size=(720, 1280), hfov_deg=100.0, seed=0, vehicles=None):
    """Render a night dashcam clip under the patrol car's own headlights.

    Default scene, spaced so one stopped truck is in view at a time:
    A dark truck stopped on the left shoulder (no tape, lamps off) at 140 m;
    B compliant stopped truck at 320 m; D stopped truck with fake tape at
    520 m; C a truck moving ahead in lane with lamps on."""
    import math
    rng = np.random.default_rng(seed)
    H, W = size
    S = 1
    f = (W * S / 2) / math.tan(math.radians(hfov_deg / 2))
    cx, cy = W * S / 2, H * S / 2
    cam_h = 1.3
    v_ego = ego_kmh / 3.6
    if vehicles is None:
        vehicles = [
            {"name": "A", "x": -3.5, "z0": 140, "v": 0, "tape": 0.0, "lamps": False},
            {"name": "B", "x": -3.7, "z0": 320, "v": 0, "tape": 1.0, "lamps": False},
            {"name": "C", "x": 0.2, "z0": 60, "v": 58 / 3.6, "tape": 1.0, "lamps": True},
            {"name": "D", "x": -3.6, "z0": 520, "v": 0, "tape": 0.12, "lamps": False},
        ]
    k = 0.6 * 45 ** 2  # plate luminance 0.6 at 45 m (high beam)

    def rect(canvas, X, Y0, Y1, Z, wm, colour, value):
        u0 = cx + f * (X - wm / 2) / Z
        u1 = cx + f * (X + wm / 2) / Z
        v0 = cy + f * (cam_h - Y1) / Z
        v1 = cy + f * (cam_h - Y0) / Z
        x0, x1 = int(math.floor(u0)), int(math.ceil(u1))
        y0, y1 = int(math.floor(v0)), int(math.ceil(v1))
        if x1 < 0 or x0 >= W * S or y1 < 0 or y0 >= H * S:
            return
        # Partial-pixel coverage on the edges keeps far objects honest.
        xs = np.clip(np.minimum(np.arange(x0, x1) + 1, u1) - np.maximum(np.arange(x0, x1), u0), 0, 1)
        ys = np.clip(np.minimum(np.arange(y0, y1) + 1, v1) - np.maximum(np.arange(y0, y1), v0), 0, 1)
        cov = np.outer(ys, xs)
        ya, xa = max(0, y0), max(0, x0)
        yb, xb = min(H * S, y1), min(W * S, x1)
        cov = cov[ya - y0:yb - y0, xa - x0:xb - x0]
        canvas[ya:yb, xa:xb] += cov[..., None] * np.array(colour, np.float32) * value

    frames, truth = [], []
    n = int(duration_s * fps)
    noise_bank = [rng.normal(0, 0.002, (H, W, 3)).astype(np.float32) for _ in range(4)]
    for i in range(n):
        t = i / fps
        canvas = np.zeros((H * S, W * S, 3), np.float32)
        canvas[int(cy):] = 0.004
        for veh in vehicles:
            Z = veh["z0"] + veh["v"] * t - v_ego * t
            if Z < 4:
                continue
            ret = k / Z ** 2
            body = 0.02 * k / Z ** 2 * 0.004
            rect(canvas, veh["x"], 0.4, 3.0, Z, 2.45, (1, 1, 1), min(body, 0.01))
            rect(canvas, veh["x"], 0.6, 0.8, Z, 0.34, YELLOW, ret / LUM(YELLOW))
            if veh["tape"] > 0:
                red = 0.27 * ret / LUM(RED) * veh["tape"]
                for row in (0.45, 2.75):
                    for j in range(7):
                        xs = veh["x"] - 1.1 + j * 0.34
                        rect(canvas, xs + 0.13, row, row + 0.05, Z, 0.27, RED, red)
            if veh["lamps"]:
                for side in (-1.0, 1.0):
                    rect(canvas, veh["x"] + side, 0.85, 1.0, Z, 0.15, (0.05, 0.05, 1.0), 2.0)
            truth.append({"frame": i, "name": veh["name"], "z": Z})
        img = canvas if S == 1 else cv2.resize(canvas, (W, H), interpolation=cv2.INTER_AREA)
        img = cv2.GaussianBlur(img, (0, 0), 0.6)
        img += noise_bank[i % 4]
        frames.append(to_display(np.clip(img, 0, 1)))
    return frames, vehicles


def write_video(frames, path, fps):
    h, w = frames[0].shape[:2]
    vw = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    for fr in frames:
        vw.write(fr)
    vw.release()
