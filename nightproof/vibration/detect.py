"""Speed breakers, potholes and roughness from phone vibration (features 8, 9).

A phone in a cup holder or on a mount feels the road. We take the part of
the acceleration along gravity (works in any phone orientation), remove the
slow part, and look for:
  - humps: a strong jolt at low speed that the driver slowed down for,
  - potholes: a sharp jolt with no slowing,
  - roughness: the RMS vertical vibration over each 100 m.
Thresholds are ASSUMPTIONS until compared with a tape-measured hump survey
and RoadLab Pro readings on a good and a bad road.
"""
from __future__ import annotations

import numpy as np

from .. import geo

G = 9.81
HUMP_PEAK_G = 0.22
POTHOLE_PEAK_G = 0.45
HARSH_HUMP_G = 0.55         # at or below 25 km/h: steeper than an IRC:99 hump
ROUGH_RMS = 0.9             # m/s^2
POTHOLED_RMS = 1.8
SEGMENT_M = 100.0


def _movavg(x, n):
    n = max(1, int(n))
    k = np.ones(n) / n
    pad = np.pad(x, (n // 2, n - 1 - n // 2), mode="edge")
    return np.convolve(pad, k, mode="valid")


def vertical(drive: dict) -> np.ndarray:
    fs = drive["fs"]
    a = np.stack([drive["ax"], drive["ay"], drive["az"]], axis=1)
    if drive.get("gravity_free"):
        # No gravity to say which way is down. Road jolts are mostly vertical, so the
        # main direction of the jolts (first principal component) is taken as vertical.
        hp = a - np.stack([_movavg(a[:, i], fs * 0.5) for i in range(3)], axis=1)
        w, v = np.linalg.eigh(np.cov(hp.T))
        av = hp @ v[:, -1]
        return _movavg(av, max(1, fs / 25))
    grav = np.stack([_movavg(a[:, i], fs * 1.0) for i in range(3)], axis=1)
    gh = grav / (np.linalg.norm(grav, axis=1, keepdims=True) + 1e-9)
    av = (a * gh).sum(axis=1)
    hp = av - _movavg(av, fs * 0.5)
    return _movavg(hp, max(1, fs / 25))  # remove >~25 Hz buzz


def analyse(drive: dict) -> dict:
    fs = drive["fs"]
    t = drive["t"]
    av = vertical(drive)
    speed = drive.get("speed", np.full_like(t, np.nan)) * 3.6
    has_gps = "lat" in drive

    # Events: peaks of |a_v| above the hump threshold, at least 2 s apart.
    mag = np.abs(av)
    events = []
    above = np.flatnonzero(mag > HUMP_PEAK_G * G)
    i = 0
    while i < len(above):
        j = i
        while j + 1 < len(above) and above[j + 1] - above[j] < 2 * fs:
            j += 1
        seg = above[i:j + 1]
        k = seg[np.argmax(mag[seg])]
        peak = float(mag[k] / G)
        v_at = float(speed[k]) if np.isfinite(speed[k]) else None
        lo = max(0, k - int(10 * fs))
        hi = max(lo + 1, k - int(1.5 * fs))
        v_before = float(np.nanmax(speed[lo:hi])) if np.isfinite(speed[lo:hi]).any() else None
        slowed = v_at is not None and v_before is not None and v_before - v_at >= 8 and v_at <= 40
        # Two jolts (front and rear axle) within ~1.5 s also suggests a hump.
        double = len(seg) > 1 and (seg[-1] - seg[0]) / fs > 0.15
        if slowed or (double and v_at is not None and v_at <= 35):
            kind = "hump"
        elif peak >= POTHOLE_PEAK_G:
            kind = "pothole"
        else:
            i = j + 1
            continue
        ev = {"kind": kind, "t": round(float(t[k]), 2), "peak_g": round(peak, 2),
              "speed_kmh": None if v_at is None else round(v_at, 1),
              "slowed_from_kmh": None if v_before is None else round(v_before, 1)}
        if has_gps:
            ev["lat"], ev["lon"] = float(drive["lat"][k]), float(drive["lon"][k])
        if kind == "hump":
            ev["harsh"] = bool(peak >= HARSH_HUMP_G and (v_at or 99) <= 25)
            ev["note"] = ("Harsh for its crossing speed: likely steeper than IRC:99" if ev["harsh"] else
                          "Driver slowed for it" if slowed else "Two-axle jolt at low speed")
        events.append(ev)
        i = j + 1

    # Roughness per 100 m of travel, only while moving.
    segments = []
    if has_gps:
        lat, lon = drive["lat"], drive["lon"]
        step = max(1, int(fs / 5))
        d = np.zeros(len(t))
        for a_ in range(step, len(t), step):
            d[a_:a_ + step] = d[a_ - step] + geo.haversine(lat[a_ - step], lon[a_ - step], lat[a_], lon[a_])
        start = 0
        for e in np.arange(SEGMENT_M, d[-1] + SEGMENT_M, SEGMENT_M):
            idx = np.flatnonzero((d >= e - SEGMENT_M) & (d < e))
            if len(idx) < fs:
                continue
            moving = idx[np.nan_to_num(speed[idx]) > 15]
            if len(moving) < fs:
                continue
            rms = float(np.sqrt(np.mean(av[moving] ** 2)))
            cls = "potholed" if rms >= POTHOLED_RMS else "rough" if rms >= ROUGH_RMS else "smooth"
            mid = idx[len(idx) // 2]
            segments.append({"start_m": round(e - SEGMENT_M), "end_m": round(e), "rms": round(rms, 3), "class": cls,
                             "lat": float(lat[mid]), "lon": float(lon[mid]),
                             "speed_kmh": round(float(np.nanmean(speed[moving])), 1)})
            start = e
    return {"events": events, "segments": segments, "duration_s": round(float(t[-1] - t[0]), 1),
            "samples": int(len(t)), "fs": fs,
            "thresholds": {"hump_g": HUMP_PEAK_G, "pothole_g": POTHOLE_PEAK_G, "rough_rms": ROUGH_RMS,
                           "potholed_rms": POTHOLED_RMS, "note": "ASSUMPTIONS until field-calibrated"}}
