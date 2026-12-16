"""Isolate retro-reflectors with the flash-difference trick and measure blobs.

Under a light placed next to the lens, ordinary surfaces get a little
brighter, while retro-reflective tape and number plates send the light
straight back and get hundreds of times brighter. Subtracting the no-flash
frame removes streetlights, lamps and ambient light, leaving only what the
flash itself returned: what headlights would see.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

from .imageio import luminance


@dataclass
class Blob:
    id: int
    x: int
    y: int
    w: int
    h: int
    area: int
    cx: float
    cy: float
    lum: float            # median returned luminance (linear 0..1)
    rgb: tuple            # median returned (r, g, b), linear
    colour: str           # red | yellow | white
    clipped: float        # share of pixels clipped in the flash frame
    fill: float           # area / bbox area
    role: str = "unknown"  # plate | tape | reflector | noise
    quality: float | None = None
    notes: list = field(default_factory=list)

    @property
    def aspect(self) -> float:
        return self.w / max(1, self.h)

    @property
    def elong(self) -> float:
        return max(self.w, self.h) / max(1, min(self.w, self.h))

    def box(self):
        return (self.x, self.y, self.w, self.h)

    def as_dict(self):
        return {"id": self.id, "box": [self.x, self.y, self.w, self.h], "area": self.area,
                "lum": round(self.lum, 5), "colour": self.colour, "clipped": round(self.clipped, 3),
                "role": self.role, "quality": None if self.quality is None else round(self.quality, 3),
                "notes": self.notes}


def classify_colour(r: float, g: float, b: float) -> str:
    s = r + g + b + 1e-9
    rn, gn, bn = r / s, g / s, b / s
    if rn >= 0.55 and gn < 0.30:
        return "red"
    if rn >= 0.33 and gn >= 0.28 and bn < 0.20:
        return "yellow"
    return "white"


def ring_colour(lin: np.ndarray, labels: np.ndarray, idx: int, box, sat_level: float = 0.95):
    """Colour of a saturated blob, read from its unsaturated fringe.

    A clipped red strip reads (1, 1, 1) inside, so it would look white; the
    bloom around it keeps the true colour."""
    x, y, w, h = box
    H, W = labels.shape
    x0, y0, x1, y1 = max(0, x - 3), max(0, y - 3), min(W, x + w + 3), min(H, y + h + 3)
    sel = (labels[y0:y1, x0:x1] == idx).astype(np.uint8)
    ring = cv2.dilate(sel, np.ones((5, 5), np.uint8)).astype(bool) & ~sel.astype(bool)
    px = lin[y0:y1, x0:x1][ring]
    if len(px) == 0:
        return None
    px = px[px.max(axis=1) < sat_level]
    if len(px) < 3:
        return None
    return classify_colour(float(px[:, 2].sum()), float(px[:, 1].sum()), float(px[:, 0].sum()))


def returned_light(lin_flash: np.ndarray, lin_noflash: np.ndarray | None) -> np.ndarray:
    if lin_noflash is None:
        return lin_flash.copy()
    return np.clip(lin_flash - lin_noflash, 0, None)


def find_blobs(diff: np.ndarray, flash_u8: np.ndarray, roi=None, min_area: int | None = None,
               weak_factor: float = 3.0):
    """Threshold the returned-light image and measure each retro-reflective blob.

    Returns (blobs, labels, threshold)."""
    lum = luminance(diff)
    h, w = lum.shape
    region = lum if roi is None else lum[roi[1]:roi[1] + roi[3], roi[0]:roi[0] + roi[2]]
    diffuse = float(np.percentile(region, 75))
    thr = max(weak_factor * diffuse, 0.004)
    mask = (lum > thr).astype(np.uint8)
    if roi is not None:
        keep = np.zeros_like(mask)
        x, y, rw, rh = roi
        keep[y:y + rh, x:x + rw] = 1
        mask &= keep
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    n, labels, stats, cents = cv2.connectedComponentsWithStats(mask, connectivity=8)
    if min_area is None:
        min_area = max(10, int(2e-5 * h * w))
    clipped_px = (flash_u8.max(axis=2) >= 250)
    blobs = []
    for i in range(1, n):
        x, y, bw, bh, area = (int(v) for v in stats[i])
        if area < min_area:
            continue
        sel = labels[y:y + bh, x:x + bw] == i
        patch = diff[y:y + bh, x:x + bw][sel]
        b_, g_, r_ = (float(np.median(patch[:, k])) for k in range(3))
        clip = float(clipped_px[y:y + bh, x:x + bw][sel].mean())
        colour = classify_colour(r_, g_, b_)
        if clip > 0.3:
            colour = ring_colour(diff, labels, i, (x, y, bw, bh)) or colour
        blobs.append(Blob(
            id=i, x=x, y=y, w=bw, h=bh, area=area, cx=float(cents[i][0]), cy=float(cents[i][1]),
            lum=float(np.median(lum[y:y + bh, x:x + bw][sel])), rgb=(r_, g_, b_),
            colour=colour, clipped=clip,
            fill=area / float(bw * bh)))
    return blobs, labels, thr


def find_lamps(lin_noflash: np.ndarray, noflash_u8: np.ndarray, min_area: int = 8):
    """Self-lit red lamps: bright and red in the frame WITHOUT flash."""
    lum = luminance(lin_noflash)
    floor = max(0.06, 25 * float(np.median(lum)))
    b, g, r = lin_noflash[..., 0], lin_noflash[..., 1], lin_noflash[..., 2]
    reddish = r > 1.6 * np.maximum(g, b)
    hot = noflash_u8[..., 2] >= 245  # clipped red channel
    mask = ((lum > floor) | hot) & (reddish | hot)
    mask = cv2.dilate(mask.astype(np.uint8), np.ones((3, 3), np.uint8))
    n, labels, stats, cents = cv2.connectedComponentsWithStats(mask, connectivity=8)
    lamps = []
    for i in range(1, n):
        x, y, bw, bh, area = (int(v) for v in stats[i])
        if area < min_area:
            continue
        sel = labels[y:y + bh, x:x + bw] == i
        patch = lin_noflash[y:y + bh, x:x + bw][sel]
        rr, gg, bb = float(patch[:, 2].mean()), float(patch[:, 1].mean()), float(patch[:, 0].mean())
        if rr < 1.3 * max(gg, bb):
            continue
        lamps.append({"box": [x, y, bw, bh], "cx": float(cents[i][0]), "cy": float(cents[i][1]),
                      "area": area, "brightness": float(lum[y:y + bh, x:x + bw][sel].mean())})
    return lamps


def painted_red_strips(lin_flash: np.ndarray, retro_mask: np.ndarray, roi, plate_lum: float):
    """Red strips the flash lights only diffusely: red tape or paint that does
    not retro-reflect. A common sign of fake tape."""
    x, y, w, h = roi
    crop = lin_flash[y:y + h, x:x + w]
    b, g, r = crop[..., 0], crop[..., 1], crop[..., 2]
    lum = luminance(crop)
    red = (r > 2.2 * np.maximum(g, b)) & (lum > 0.002) & (lum < 0.03 * max(plate_lum, 1e-3))
    red &= ~retro_mask[y:y + h, x:x + w].astype(bool)
    red = cv2.morphologyEx(red.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    n, _, stats, _ = cv2.connectedComponentsWithStats(red, connectivity=8)
    strips = []
    for i in range(1, n):
        sx, sy, sw, sh, area = (int(v) for v in stats[i])
        if area >= max(30, 0.0005 * w * h) and max(sw, sh) >= 3 * min(sw, sh):
            strips.append([sx + x, sy + y, sw, sh])
    return strips
