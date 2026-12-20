"""Dark stopped-vehicle finder for patrol and night-bus dashcams (feature 2).

Under the patrol car's own headlights every legal vehicle's number plate
lights up, because its film is retro-reflective by law. The plate is then
used twice as a ruler:
  1. Distance: its size is fixed by the HSRP standard, so its apparent size
     gives distance, and the change in distance over time gives closing
     speed. A vehicle closing at the patrol car's own speed is stopped.
  2. Darkness: the tape and lamps around the plate, compared with the plate,
     tell how much light the vehicle returns against a compliant rear.
Stopped vehicles are ranked by darkness x (traffic speed)^2.
"""
from __future__ import annotations

import math

import cv2
import numpy as np

from .. import config
from ..vision.imageio import linear, luminance
from ..vision.reflect import classify_colour

PLATE_SQRT_AREA_M = math.sqrt(0.34 * 0.20)
COMPLIANT_LIGHT = (0.8 * 2.45 * 0.05) / (0.34 * 0.20) * config.DEFAULT_EXPECTED_RATIO["red"]
DARK_Q = 0.3
BRIGHT_THR = 0.04


def _measure(lin, lum, sel, ox, oy, core=True, others=None):
    """Measure one part. sel is a boolean mask in the local window at (ox, oy)."""
    ys, xs = np.nonzero(sel)
    x, y = ox + int(xs.min()), oy + int(ys.min())
    w, h = int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)
    llin = lin[oy:oy + sel.shape[0], ox:ox + sel.shape[1]]
    llum = lum[oy:oy + sel.shape[0], ox:ox + sel.shape[1]]
    px = llin[sel]
    r, g, b = float(px[:, 2].mean()), float(px[:, 1].mean()), float(px[:, 0].mean())
    colour = classify_colour(r, g, b)
    clipped = float((px.max(axis=1) >= 0.99).mean())
    peak = float(llum[sel].max())
    own = cv2.dilate(sel.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
    if others is not None:
        own &= ~others
    own &= llum <= peak * 1.001            # never borrow a brighter neighbour's light
    if clipped > 0.3:
        size = float((own & (llum >= 0.5 * peak)).sum())
        # Saturated: read the colour from this part's own unsaturated fringe.
        ring = cv2.dilate(sel.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool) & ~sel
        if others is not None:
            ring &= ~others
        rp = llin[ring]
        rp = rp[rp.max(axis=1) < 0.95] if len(rp) else rp
        colour = classify_colour(float(rp[:, 2].sum()), float(rp[:, 1].sum()), float(rp[:, 0].sum())) \
            if len(rp) >= 3 else "unknown"
    else:
        size = float(llum[own].sum() / max(peak, 1e-6))
    return {"x": x, "y": y, "w": w, "h": h, "area": int(sel.sum()), "area_hm": max(1.0, size),
            "cx": x + w / 2.0, "cy": y + h / 2.0, "clipped": clipped, "core": core, "peak": peak,
            "lum": float(llum[sel].mean()), "colour": colour}


def _blobs(frame):
    """Bright blobs under the headlights. Each low-threshold component is
    split at half its peak, so tape blooming into the plate stays separate."""
    lin = linear(frame)
    lum = luminance(lin)
    H, W = lum.shape
    mask = (lum > BRIGHT_THR).astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    out = []
    for i in range(1, n):
        x, y, w, h, area = (int(v) for v in stats[i])
        if area < 2:
            continue
        ox, oy = max(0, x - 3), max(0, y - 3)
        ex, ey = min(W, x + w + 3), min(H, y + h + 3)
        comp = labels[oy:ey, ox:ex] == i
        sub = lum[oy:ey, ox:ex]
        peak = float(sub[comp].max())
        core = comp & (sub >= 0.5 * peak)
        grown = cv2.dilate(core.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
        halo = cv2.dilate(core.astype(np.uint8), np.ones((7, 7), np.uint8)).astype(bool)
        rest = comp & ~grown
        masks = []
        nc, cl = cv2.connectedComponents(core.astype(np.uint8), connectivity=8)
        for j in range(1, nc):
            m = cl == j
            if m.sum() >= 2:
                masks.append((m, True))
        nr, rl = cv2.connectedComponents(rest.astype(np.uint8), connectivity=8)
        for j in range(1, nr):
            m = rl == j
            if m.sum() < 2:
                continue
            pk = np.unravel_index(np.argmax(np.where(m, sub, -1)), m.shape)
            if halo[pk]:
                continue                       # blur fringe of a core
            masks.append((m, False))
        for k, (m, is_core) in enumerate(masks):
            others = np.zeros_like(m)
            for kk, (mm, _) in enumerate(masks):
                if kk != k:
                    others |= cv2.dilate(mm.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
            out.append(_measure(lin, lum, m, ox, oy, core=is_core, others=others))
    return out


def _vehicles(blobs):
    """Group blobs around each plate-like blob."""
    def plate_shape(b):
        ar = b["w"] / max(1, b["h"])
        return (b["area"] <= 12 and 0.8 <= ar <= 3.0) or 1.2 <= ar <= 2.6 or 3.4 <= ar <= 5.0
    plates = [b for b in blobs if b["core"] and b["colour"] in ("white", "yellow") and plate_shape(b)]
    used, groups = set(), []
    for p in sorted(plates, key=lambda b: -b["area"]):
        if id(p) in used:
            continue
        s = math.sqrt(p["area_hm"])
        rear = s * 2.45 / PLATE_SQRT_AREA_M
        members = []
        for b in blobs:
            if b is p or id(b) in used:
                continue
            if abs(b["cx"] - p["cx"]) <= 0.7 * rear and -1.1 * rear <= b["cy"] - p["cy"] <= 0.35 * rear:
                if b in plates:
                    continue  # a plate-shaped blob is another vehicle's plate, not tape
                members.append(b)
        used.add(id(p))
        for m in members:
            used.add(id(m))
        groups.append({"plate": p, "members": members, "s": s})
    return groups


def _light(group):
    p = group["plate"]
    plate_light = p["area"] * p["lum"]
    other = sum(m["area"] * min(m["lum"], p["lum"]) for m in group["members"])
    return other / max(plate_light, 1e-9) / COMPLIANT_LIGHT


class _Track:
    def __init__(self, tid, t, g, frame_idx):
        self.id = tid
        self.obs = []
        self.add(t, g, frame_idx)

    def add(self, t, g, frame_idx):
        self.obs.append({"t": t, "cx": g["plate"]["cx"], "cy": g["plate"]["cy"], "s": g["s"], "q": _light(g),
                         "members": len(g["members"]), "frame": frame_idx, "box": _group_box(g)})

    @property
    def last(self):
        return self.obs[-1]


def _group_box(g):
    items = [g["plate"]] + g["members"]
    x0 = min(b["x"] for b in items)
    y0 = min(b["y"] for b in items)
    x1 = max(b["x"] + b["w"] for b in items)
    y1 = max(b["y"] + b["h"] for b in items)
    return [x0, y0, x1 - x0, y1 - y0]


def _stitch(tracks, fps):
    """Join a track that ends with one that starts just after, where it was headed."""
    tracks = sorted(tracks, key=lambda t: t.obs[0]["t"])
    merged = True
    while merged:
        merged = False
        for a in tracks:
            if len(a.obs) < 3:
                continue
            la, pa = a.obs[-1], a.obs[-2]
            for b in tracks:
                if b is a or not b.obs:
                    continue
                fb = b.obs[0]
                gap = fb["t"] - la["t"]
                if not (0 < gap <= 0.6):
                    continue
                k = gap * fps
                px = la["cx"] + (la["cx"] - pa["cx"]) * k
                py = la["cy"] + (la["cy"] - pa["cy"]) * k
                if math.hypot(fb["cx"] - px, fb["cy"] - py) <= 20 + 3 * la["s"] and 0.4 < fb["s"] / max(la["s"], .5) < 2.5:
                    a.obs += b.obs
                    b.obs = []
                    merged = True
                    break
            if merged:
                break
        tracks = [t for t in tracks if t.obs]
    return tracks


def analyse_frames(frames, fps: float, ego_kmh=None, gps=None, hfov_deg: float = 100.0, keep_snapshots=True,
                   enforcement: bool = False, psf: float = 2.0) -> dict:
    """frames: iterable of BGR frames. ego_kmh: constant speed, or gps: dict with
    arrays t, lat, lon, speed (m/s) aligned to video time."""
    tracks, done, next_id = [], [], 1
    snaps = {}
    psf_samples = []
    width = height = None
    f_px = None
    for idx, frame in enumerate(frames):
        if width is None:
            height, width = frame.shape[:2]
            f_px = (width / 2) / math.tan(math.radians(hfov_deg / 2))
        t = idx / fps
        blobs = _blobs(frame)
        psf_samples += [b["area_hm"] for b in blobs if b["core"] and b["clipped"] < 0.05 and b["area"] <= 4
                        and b["peak"] < 0.5]
        groups = _vehicles(blobs)
        claimed = set()
        for tr in tracks:
            lo = tr.last
            best, bd = None, 1e9
            for gi, g in enumerate(groups):
                if gi in claimed:
                    continue
                d = math.hypot(g["plate"]["cx"] - lo["cx"], g["plate"]["cy"] - lo["cy"])
                gate = 25 + 3.0 * lo["s"]
                if d < gate and 0.6 < g["s"] / max(lo["s"], 0.5) < 1.8 and d < bd:
                    best, bd = gi, d
            if best is not None:
                claimed.add(best)
                tr.add(t, groups[best], idx)
                if keep_snapshots and groups[best]["s"] >= 6:
                    snaps[tr.id] = (idx, frame.copy(), _group_box(groups[best]), groups[best]["plate"])
        alive = []
        for tr in tracks:
            if tr.last["frame"] >= idx - 3:
                alive.append(tr)
            else:
                done.append(tr)
        tracks = alive
        for gi, g in enumerate(groups):
            if gi not in claimed:
                tracks.append(_Track(next_id, t, g, idx))
                next_id += 1
    done += tracks
    done = _stitch(done, fps)
    if f_px is None:
        return {"vehicles": [], "frames": 0}

    def ego_at(t):
        if gps is not None and "speed" in gps:
            return float(np.interp(t, gps["t"], gps["speed"])) * 3.6
        return float(ego_kmh or 60.0)

    def pos_at(t):
        if gps is not None and "lat" in gps:
            return float(np.interp(t, gps["t"], gps["lat"])), float(np.interp(t, gps["t"], gps["lon"]))
        return None, None

    # Blur makes small blobs look bigger; subtract the camera's point-spread area.
    # psf: the camera's point-spread area in px^2 (about 2 for a sharp dashcam).
    # Set it per camera from a frame of distant point lights.
    if psf is None:
        psf = float(np.clip(np.percentile(psf_samples, 5), 0.5, 4.0)) if len(psf_samples) >= 20 else 2.0
    vehicles = []
    for tr in done:
        for o in tr.obs:
            o["s_true"] = math.sqrt(max(o["s"] ** 2 - psf, 0.25))
        obs = [o for o in tr.obs if o["s_true"] >= 1.0]
        if len(obs) < 6:
            continue
        ts = np.array([o["t"] for o in obs])
        inv = np.array([1.0 / o["s_true"] for o in obs])
        dist = f_px * PLATE_SQRT_AREA_M * inv            # metres, from plate size
        b, a = np.polyfit(ts, dist, 1)                    # dist = a + b t
        closing_kmh = -b * 3.6
        t_mid = float(np.median(ts))
        ego = ego_at(t_mid)
        oncoming = bool(closing_kmh > 1.5 * ego)
        stopped = bool(ego > 15 and 0.6 * ego <= closing_kmh <= 1.5 * ego)
        closing_kmh = float(closing_kmh)
        x_lat = float(np.median([(o["cx"] - width / 2) * d / f_px for o, d in zip(obs, dist)]))
        near = [o["q"] for o, d in zip(obs, dist) if 10 <= d <= 60] or [o["q"] for o in obs[-5:]]
        q = float(np.median(near))
        darkness = float(max(0.0, 1.0 - min(1.0, q)))
        first_seen = float(dist[0])
        tape_seen = [float(d) for o, d in zip(obs, dist) if o["members"] > 0]
        tape_first = tape_seen[0] if tape_seen else None
        priority = darkness * (ego / 100.0) ** 2 * 100 if stopped else 0.0
        lat, lon = pos_at(float(ts[-1]))
        v = {"track": tr.id, "stopped": bool(stopped), "oncoming": oncoming, "closing_kmh": round(closing_kmh, 1), "ego_kmh": round(ego, 1),
             "first_seen_m": round(first_seen, 1), "last_seen_m": round(float(dist[-1]), 1),
             "lateral_m": round(x_lat, 2),
             "position": "left shoulder" if x_lat < -2.0 else ("ahead in lane" if abs(x_lat) <= 2.0 else "right"),
             "conspicuity": round(q, 3), "darkness": round(darkness, 3), "dark": bool(q < DARK_Q),
             "priority": round(priority, 1), "seen_frames": len(obs), "t_first": round(float(ts[0]), 2),
             "t_last": round(float(ts[-1]), 2), "lat": lat, "lon": lon,
             "tape_first_seen_m": None if tape_first is None else round(tape_first, 1),
             "seeing_m_est": round(first_seen, 1)}
        if keep_snapshots and tr.id in snaps:
            fi, img, box, plate = snaps[tr.id]
            v["snapshot_jpg"] = _snapshot(img, box, plate, v, enforcement)
            v["snapshot_frame"] = fi
        vehicles.append(v)
    vehicles.sort(key=lambda v: -v["priority"])
    return {"vehicles": vehicles, "frames": idx + 1, "fps": fps, "f_px": round(f_px, 1), "hfov_deg": hfov_deg,
            "psf_area_px": round(psf, 2),
            "dark_stopped": [v for v in vehicles if v["stopped"] and v["dark"]],
            "note": "Distances use the HSRP two-line plate size (340 x 200 mm). Darkness compares light around the "
                    "plate with a compliant rear. Thresholds are ASSUMPTIONS until the patrol drive is labelled."}


def _snapshot(img, box, plate, v, enforcement):
    out = img.copy()
    x, y, w, h = box
    pad = int(max(w, h) * 0.6) + 20
    if not enforcement:
        px, py, pw, ph = plate["x"], plate["y"], plate["w"], plate["h"]
        # Privacy: outside enforcement mode the plate is blanked.
        out[max(0, py - 2):py + ph + 2, max(0, px - 2):px + pw + 2] = 128
    col = (60, 60, 240) if v["dark"] else (90, 200, 60)
    cv2.rectangle(out, (x - 4, y - 4), (x + w + 4, y + h + 4), col, 2)
    label = f"{'DARK' if v['dark'] else 'lit'} {'STOPPED' if v['stopped'] else 'moving'}  light {v['conspicuity']:.0%}"
    H, W = out.shape[:2]
    x0, y0 = max(0, x - pad), max(0, y - pad)
    x1, y1 = min(W, x + w + pad), min(H, y + h + pad)
    crop = out[y0:y1, x0:x1]
    # Small, distant vehicles are enlarged, and the label gets its own strip so it is never cut off.
    k = max(1.0, 420 / crop.shape[1])
    crop = cv2.resize(crop, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC)
    crop = cv2.copyMakeBorder(crop, 30, 0, 0, 0, cv2.BORDER_CONSTANT, value=(24, 18, 14))
    cv2.putText(crop, label, (10, 21), cv2.FONT_HERSHEY_SIMPLEX, 0.6, col, 1, cv2.LINE_AA)
    return cv2.imencode(".jpg", crop, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes()


def analyse_video(path, ego_kmh=None, gps=None, hfov_deg: float = 100.0, target_fps: float = 10.0,
                  enforcement: bool = False, max_seconds: float = 600, psf: float = 2.0) -> dict:
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise ValueError("could not open video")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    step = max(1, int(round(fps / target_fps)))

    def gen():
        i = 0
        while True:
            ok, frame = cap.read()
            if not ok or i / fps > max_seconds:
                break
            if i % step == 0:
                h, w = frame.shape[:2]
                if w > 1280:
                    frame = cv2.resize(frame, (1280, int(h * 1280 / w)), interpolation=cv2.INTER_AREA)
                yield frame
            i += 1

    try:
        return analyse_frames(gen(), fps / step, ego_kmh=ego_kmh, gps=gps, hfov_deg=hfov_deg, enforcement=enforcement,
                              psf=psf)
    finally:
        cap.release()
