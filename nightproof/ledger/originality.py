"""Is a citizen's photo genuine, fresh and taken where it claims?

Layers (see README section 3):
 1. Captured in the app, not picked from the gallery, and signed on the
    phone (ECDSA P-256 via WebCrypto) together with GPS, time and motion.
 2. Fresh: signed within 15 minutes of upload, or queued offline (flagged).
 3. Place: on a mapped road, with usable GPS accuracy.
 4. Hand motion during capture (an emulator or replayed feed has none).
 5. Gallery uploads: EXIF date and editing-software tags.
 6. Photo of a screen: a moire heuristic.
 7. Duplicates: perceptual hash against photos already on file.
 8. Content check by an image model: NOT in the proof of concept; such
    reports go to a human reviewer.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import time

import cv2
import numpy as np

from .. import config


def dhash(image_bytes: bytes) -> str | None:
    arr = cv2.imdecode(np.frombuffer(image_bytes, np.uint8), cv2.IMREAD_GRAYSCALE)
    if arr is None:
        return None
    small = cv2.resize(arr, (9, 8), interpolation=cv2.INTER_AREA)
    bits = (small[:, 1:] > small[:, :-1]).flatten()
    return f"{int(''.join('1' if b else '0' for b in bits), 2):016x}"


def canonical_payload(image_sha256: str, meta: dict) -> bytes:
    """The exact bytes the phone signs. Must match web/shared/sign.js."""
    return "|".join([
        image_sha256, f"{float(meta['lat']):.6f}", f"{float(meta['lon']):.6f}",
        str(int(meta["capture_ts"])), str(meta.get("kind", "")),
    ]).encode()


def verify_signature(payload: bytes, signature_b64: str, jwk: dict) -> bool:
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
    except ImportError:
        raise RuntimeError("pip install cryptography to verify signatures")

    def b64u(s):
        return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))

    try:
        x = int.from_bytes(b64u(jwk["x"]), "big")
        y = int.from_bytes(b64u(jwk["y"]), "big")
        key = ec.EllipticCurvePublicNumbers(x, y, ec.SECP256R1()).public_key()
        raw = base64.b64decode(signature_b64)
        r, s = int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")
        key.verify(encode_dss_signature(r, s), payload, ec.ECDSA(hashes.SHA256()))
        return True
    except (InvalidSignature, ValueError, KeyError, TypeError):
        return False


def reporter_id(jwk: dict) -> str:
    # Must match web/shared/sign.js reporterId(): JSON.stringify({x, y}) has no spaces.
    return hashlib.sha256(json.dumps({"x": jwk.get("x"), "y": jwk.get("y")}, separators=(",", ":")).encode()).hexdigest()[:16]


def screen_photo_score(image_bytes: bytes) -> float:
    """Heuristic: a photo of a screen shows sharp periodic peaks (moire)."""
    g = cv2.imdecode(np.frombuffer(image_bytes, np.uint8), cv2.IMREAD_GRAYSCALE)
    if g is None:
        return 0.0
    g = cv2.resize(g, (512, 512)).astype(np.float32)
    g -= g.mean()
    spec = np.abs(np.fft.fftshift(np.fft.fft2(g * np.outer(np.hanning(512), np.hanning(512)))))
    yy, xx = np.mgrid[-256:256, -256:256]
    r = np.hypot(xx, yy)
    band = spec[(r > 60) & (r < 240)]
    return float(band.max() / (np.median(band) + 1e-6)) / 100.0


def exif_info(image_bytes: bytes) -> dict:
    try:
        from PIL import Image
        img = Image.open(io.BytesIO(image_bytes))
        ex = img.getexif()
        info = {"software": ex.get(305), "datetime": ex.get(306), "make": ex.get(271), "model": ex.get(272)}
        return {k: str(v) for k, v in info.items() if v}
    except Exception:
        return {}


EDITORS = ("photoshop", "snapseed", "picsart", "lightroom", "gimp", "canva", "remini", "facetune")


def check_report(image_bytes: bytes, meta: dict, ledger=None, now: float | None = None) -> dict:
    now = now or time.time()
    checks = []

    def add(name, status, detail):
        checks.append({"name": name, "status": status, "detail": detail})

    sha = hashlib.sha256(image_bytes).hexdigest()
    in_app = bool(meta.get("captured_in_app"))
    jwk = meta.get("public_key")
    if isinstance(jwk, str):
        jwk = json.loads(jwk)
    rid = reporter_id(jwk) if jwk else None
    signed = False
    if meta.get("signature") and jwk:
        signed = verify_signature(canonical_payload(sha, meta), meta["signature"], jwk)
        add("signature", "pass" if signed else "fail",
            "Signed on the phone at capture; photo, place and time untouched." if signed else
            "Signature does not match: the photo or its place or time was changed after capture.")
    else:
        add("signature", "warn", "Not signed (older app or web upload).")
    add("in_app_capture", "pass" if in_app else "warn",
        "Taken with the in-app camera." if in_app else "Picked from the gallery: lower trust until confirmed.")

    cap = meta.get("capture_ts")
    if cap:
        age = now - float(cap) / 1000.0
        if age < -120:
            add("freshness", "fail", "Capture time is in the future.")
        elif age <= config.REPORT_MAX_AGE_S:
            add("freshness", "pass", f"Uploaded {max(0, age) / 60:.0f} min after capture.")
        elif meta.get("queued_offline") and age <= 72 * 3600:
            add("freshness", "warn", f"Queued offline, uploaded {age / 3600:.1f} h after capture.")
        else:
            add("freshness", "fail", f"Uploaded {age / 3600:.1f} h after capture.")
    else:
        add("freshness", "warn", "No capture time.")

    acc = meta.get("accuracy_m")
    if acc is None:
        add("gps_accuracy", "warn", "No GPS accuracy reported.")
    else:
        acc = float(acc)
        add("gps_accuracy", "pass" if acc <= 50 else "warn", f"GPS accurate to about {acc:.0f} m.")

    motion = meta.get("motion") or []
    if len(motion) >= 5:
        mags = [float(np.linalg.norm(m)) for m in motion]
        sd = float(np.std(mags))
        add("hand_motion", "pass" if sd > 0.02 else "warn",
            f"Phone moved during capture (sd {sd:.3f} m/s^2)." if sd > 0.02 else
            "No hand motion during capture: fixed device or emulator?")
    else:
        add("hand_motion", "skip", "No motion samples.")

    if ledger is not None and meta.get("lat") is not None:
        route, off, ch, side = ledger.nearest_route(float(meta["lat"]), float(meta["lon"]))
        if route is None:
            add("on_road", "warn", "No mapped roads in this pilot yet.")
        elif off <= config.ON_ROAD_MAX_M:
            add("on_road", "pass", f"On {route['name']}, {off:.0f} m from the centreline.")
        elif off <= 500:
            add("on_road", "warn", f"{off:.0f} m from the nearest mapped road ({route['name']}).")
        else:
            add("on_road", "warn", f"Not on a mapped road in this pilot ({off / 1000:.1f} km away).")

    if not in_app:
        ex = exif_info(image_bytes)
        sw = (ex.get("software") or "").lower()
        if any(e in sw for e in EDITORS):
            add("exif", "warn", f"Edited with {ex['software']}.")
        else:
            add("exif", "pass" if ex else "warn", "Camera metadata present." if ex else "No camera metadata.")

    sp = screen_photo_score(image_bytes)
    add("screen_photo", "warn" if sp > 3.0 else "pass",
        "Looks like a photo of a screen (heuristic)." if sp > 3.0 else "No screen pattern found (heuristic).")

    ph = dhash(image_bytes)
    add("content_model", "skip", "Image-content model not in the proof of concept: a reviewer checks the photo.")

    trust = 0.5
    if ledger is not None and rid:
        rep = ledger.reporter(rid, json.dumps(jwk))
        trust = float(rep["trust"]) if rep else 0.5
    weight = trust * (1.0 if signed else 0.6) * (1.0 if in_app else 0.7)
    return {"accepted": not any(c["status"] == "fail" for c in checks), "checks": checks, "sha256": sha,
            "phash": ph, "reporter_id": rid, "trust": round(trust, 3), "weight": round(weight, 3), "signed": signed}
