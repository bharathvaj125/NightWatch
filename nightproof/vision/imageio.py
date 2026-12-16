"""Image loading, linearisation and flash/no-flash alignment."""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

_LUT = None


def _srgb_lut() -> np.ndarray:
    global _LUT
    if _LUT is None:
        v = np.arange(256, dtype=np.float32) / 255.0
        _LUT = np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4).astype(np.float32)
    return _LUT


def load(src) -> np.ndarray:
    """Load a BGR uint8 image from a path, bytes or an array."""
    if isinstance(src, np.ndarray):
        img = src
    elif isinstance(src, (bytes, bytearray, memoryview)):
        img = cv2.imdecode(np.frombuffer(src, np.uint8), cv2.IMREAD_COLOR)
    else:
        img = cv2.imread(str(Path(src)), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("could not read image")
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    return img


def fit(img: np.ndarray, max_side: int = 1600) -> np.ndarray:
    h, w = img.shape[:2]
    s = max_side / max(h, w)
    if s < 1:
        img = cv2.resize(img, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA)
    return img


def linear(img: np.ndarray) -> np.ndarray:
    """sRGB uint8 BGR -> linear float32 BGR in 0..1."""
    return _srgb_lut()[img]


def luminance(lin_bgr: np.ndarray) -> np.ndarray:
    b, g, r = lin_bgr[..., 0], lin_bgr[..., 1], lin_bgr[..., 2]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


_INV = None


def to_display(lin_bgr: np.ndarray) -> np.ndarray:
    """Linear 0..1 -> sRGB uint8, through a 16k-entry lookup table."""
    global _INV
    if _INV is None:
        v = np.linspace(0, 1, 16384)
        out = np.where(v <= 0.0031308, v * 12.92, 1.055 * np.power(v, 1 / 2.4) - 0.055)
        _INV = (out * 255 + 0.5).astype(np.uint8)
    idx = (np.clip(lin_bgr, 0, 1) * 16383 + 0.5).astype(np.int32)
    return _INV[idx]


def align_translation(moving: np.ndarray, fixed: np.ndarray, max_shift: float = 0.05):
    """Shift `moving` onto `fixed` by phase correlation of edge maps.

    Hand-held pairs taken a fraction of a second apart move by a few pixels.
    Edges are used because the flash changes brightness but not geometry.
    Returns (aligned image, (dx, dy), response)."""
    def edges(img):
        g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
        g = np.log1p(g)
        gx = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3)
        gy = cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3)
        return cv2.magnitude(gx, gy)

    a, b = edges(moving), edges(fixed)
    win = cv2.createHanningWindow(a.shape[::-1], cv2.CV_32F)
    (dx, dy), resp = cv2.phaseCorrelate(b, a, win)
    h, w = moving.shape[:2]
    if resp < 0.05 or abs(dx) > max_shift * w or abs(dy) > max_shift * h:
        return moving, (0.0, 0.0), float(resp)
    m = np.float32([[1, 0, -dx], [0, 1, -dy]])
    out = cv2.warpAffine(moving, m, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return out, (float(dx), float(dy)), float(resp)
