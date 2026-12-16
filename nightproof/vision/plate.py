"""Find the number plate: the ruler every legal vehicle carries.

CMVR Rule 50 requires the high-security registration plate (HSRP) to carry
retro-reflective film. Plate and tape are seen by the same camera, from the
same distance, under the same light, so the ratio of their brightness
cancels flash power, distance and exposure.
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from .. import config
from .imageio import luminance


@dataclass
class Plate:
    box: tuple
    lum: float
    colour: str
    clipped: float
    size_m: tuple
    px_per_m: float
    confidence: float
    source: str  # auto | manual

    def as_dict(self):
        return {"box": list(self.box), "lum": round(self.lum, 5), "colour": self.colour,
                "clipped": round(self.clipped, 3), "size_m": list(self.size_m),
                "px_per_m": round(self.px_per_m, 2), "confidence": round(self.confidence, 2),
                "source": self.source}


def _texture(lum_crop: np.ndarray, level: float) -> float:
    """Share of dark pixels inside the plate box: the characters."""
    return float((lum_crop < 0.35 * level).mean())


def _size_for(aspect: float, vehicle_class: str):
    if vehicle_class == "two_wheeler":
        return config.PLATE_SIZES["two_wheeler"]
    return config.PLATE_SIZES["two_line"] if aspect < 2.6 else config.PLATE_SIZES["one_line"]


def find_plate(blobs, diff: np.ndarray, flash_u8: np.ndarray, labels: np.ndarray,
               vehicle_class: str = "heavy", manual_box=None) -> Plate | None:
    lum = luminance(diff)
    clipped_px = flash_u8.max(axis=2) >= 250
    if manual_box is not None:
        x, y, w, h = (int(v) for v in manual_box)
        crop = lum[y:y + h, x:x + w]
        if crop.size == 0:
            return None
        u8 = cv2.normalize(np.log1p(crop * 1000), None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)
        _, bg = cv2.threshold(u8, 0, 1, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        bg = bg.astype(bool)
        if bg.sum() < 5:
            return None
        level = float(np.median(crop[bg]))
        patch = diff[y:y + h, x:x + w][bg]
        from .reflect import classify_colour
        colour = classify_colour(float(np.median(patch[:, 2])), float(np.median(patch[:, 1])),
                                 float(np.median(patch[:, 0])))
        size = _size_for(w / max(h, 1), vehicle_class)
        return Plate((x, y, w, h), level, colour, float(clipped_px[y:y + h, x:x + w][bg].mean()),
                     size, w / size[0], 1.0, "manual")

    best, best_score = None, 0.0
    for b in blobs:
        if b.colour not in ("white", "yellow"):
            continue
        if not (1.2 <= b.aspect <= 5.5) or not (0.35 <= b.fill <= 0.97):
            continue
        crop = lum[b.y:b.y + b.h, b.x:b.x + b.w]
        tex = _texture(crop, b.lum)
        if not (0.04 <= tex <= 0.6):
            continue
        aspect_fit = max(np.exp(-((b.aspect - 1.7) / 0.5) ** 2), np.exp(-((b.aspect - 4.2) / 0.8) ** 2))
        score = np.sqrt(b.area) * (0.4 + aspect_fit) * (0.5 + min(tex, 0.3) / 0.3)
        if score > best_score:
            best, best_score = b, score
    if best is None:
        return None
    # Background level: eroded blob pixels, so character edges don't pull it down.
    sel = (labels[best.y:best.y + best.h, best.x:best.x + best.w] == best.id).astype(np.uint8)
    core = cv2.erode(sel, np.ones((3, 3), np.uint8)).astype(bool)
    if core.sum() < 5:
        core = sel.astype(bool)
    level = float(np.median(lum[best.y:best.y + best.h, best.x:best.x + best.w][core]))
    best.role = "plate"
    size = _size_for(best.aspect, vehicle_class)
    conf = float(min(1.0, best_score / (np.sqrt(best.area) * 2.4)))
    return Plate(best.box(), level, best.colour, best.clipped, size, best.w / size[0], conf, "auto")
