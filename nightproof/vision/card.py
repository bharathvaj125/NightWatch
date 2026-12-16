"""Fake-tape test against the reference card.

The reference card holds patches of genuine, approved tape on matte black.
Shoot it beside the tape under test with the same flash, from the same spot:
same distance, same angle, same light. The ratio of their returned light is
then the test tape's performance as a share of genuine, with no instrument.
"""
from __future__ import annotations

import numpy as np

from .. import config
from . import imageio as io
from .imageio import luminance
from .reflect import classify_colour, find_blobs, returned_light

PASS_SHARE = 0.7
WARN_SHARE = config.FAKE_SHARE


def _box_level(diff, box):
    x, y, w, h = (int(v) for v in box)
    crop = diff[y:y + h, x:x + w]
    lum = luminance(crop)
    if lum.size == 0:
        raise ValueError("empty box")
    top = lum > np.percentile(lum, 50)
    sel = crop[top]
    return float(np.median(lum[top])), classify_colour(float(np.median(sel[:, 2])), float(np.median(sel[:, 1])),
                                                       float(np.median(sel[:, 0])))


def check_tape(flash, noflash=None, ref_box=None, test_box=None, card_side: str = "left") -> dict:
    f_u8 = io.fit(io.load(flash))
    nf_lin = None
    if noflash is not None:
        nf = io.fit(io.load(noflash))
        if nf.shape != f_u8.shape:
            import cv2
            nf = cv2.resize(nf, f_u8.shape[1::-1])
        nf, _, _ = io.align_translation(nf, f_u8)
        nf_lin = io.linear(nf)
    diff = returned_light(io.linear(f_u8), nf_lin)
    warnings = []
    if ref_box is not None and test_box is not None:
        ref_lum, ref_col = _box_level(diff, ref_box)
        test_lum, test_col = _box_level(diff, test_box)
        rb, tb = list(ref_box), list(test_box)
    else:
        blobs, _, _ = find_blobs(diff, f_u8)
        blobs = sorted(blobs, key=lambda b: b.area, reverse=True)[:6]
        if blobs:
            big = blobs[0]
            blobs = [b for b in blobs if b.area >= 0.1 * big.area and b.lum >= 0.02 * big.lum] or [big]
        if len(blobs) == 1:
            only = blobs[0]
            on_card_side = (only.cx < f_u8.shape[1] / 2) == (card_side == "left")
            if on_card_side:
                return {"verdict": "FAKE OR WORN", "share": 0.0, "ref_box": list(only.box()), "test_box": None,
                        "ref_colour": only.colour, "test_colour": None,
                        "message": "Only the genuine card patch reflected; the test tape returned no light.",
                        "warnings": ["If the test tape was out of frame, shoot again."]}
        if len(blobs) < 2:
            return {"verdict": "NOT FOUND", "share": None,
                    "warnings": ["Could not find both the card patch and the test tape. Mark them by hand."]}
        a, b = sorted(blobs[:2], key=lambda b: b.cx)
        ref, test = (a, b) if card_side == "left" else (b, a)
        ref_lum, ref_col, test_lum, test_col = ref.lum, ref.colour, test.lum, test.colour
        rb, tb = list(ref.box()), list(test.box())
        if max(ref.clipped, test.clipped) > 0.02:
            warnings.append("A patch is saturated; step back or lower the exposure and shoot again.")
    if ref_col != test_col:
        warnings.append(f"Colours differ (card {ref_col}, test {test_col}); compare like with like.")
    share = test_lum / max(ref_lum, 1e-9)
    if share >= PASS_SHARE:
        verdict = "GENUINE"
    elif share >= WARN_SHARE:
        verdict = "DOUBTFUL"
    else:
        verdict = "FAKE OR WORN"
    return {"verdict": verdict, "share": round(float(share), 3), "ref_box": rb, "test_box": tb,
            "ref_colour": ref_col, "test_colour": test_col,
            "message": f"The test tape returns {share:.0%} of the light of the genuine patch beside it.",
            "warnings": warnings}
