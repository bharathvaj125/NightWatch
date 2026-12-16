"""Read phone motion logs: our Drive app, Sensor Logger or phyphox exports.

Output is one table at a fixed rate with time (s), accel x, y, z (m/s^2,
gravity included), lat, lon and speed (m/s).
"""
from __future__ import annotations

import csv
import io
import math

import numpy as np

from .. import geo

ALIASES = {
    "t": ["t", "seconds_elapsed", "time (s)", "time_s", "time", "timestamp", "ts"],
    "ax": ["ax", "x", "accelerationx", "acceleration x (m/s^2)", "linear acceleration x (m/s^2)", "x (m/s^2)", "gfx", "acc_x"],
    "ay": ["ay", "y", "accelerationy", "acceleration y (m/s^2)", "linear acceleration y (m/s^2)", "y (m/s^2)", "gfy", "acc_y"],
    "az": ["az", "z", "accelerationz", "acceleration z (m/s^2)", "linear acceleration z (m/s^2)", "z (m/s^2)", "gfz", "acc_z"],
    "lat": ["lat", "latitude", "latitude (°)"],
    "lon": ["lon", "lng", "longitude", "longitude (°)"],
    "speed": ["speed", "speed (m/s)", "gps_speed"],
}


def _read(text: str):
    sample = text[:2000]
    dialect = csv.Sniffer().sniff(sample, delimiters=",;\t") if sample else csv.excel
    rows = list(csv.reader(io.StringIO(text), dialect))
    head = [h.strip().strip('"').lower() for h in rows[0]]
    cols = {}
    for key, names in ALIASES.items():
        for n in names:
            if n in head:
                cols[key] = head.index(n)
                break
    data = {k: [] for k in cols}
    for r in rows[1:]:
        if len(r) < len(head):
            continue
        for k, i in cols.items():
            try:
                data[k].append(float(r[i]) if r[i] != "" else math.nan)
            except ValueError:
                data[k].append(math.nan)
    return {k: np.array(v, float) for k, v in data.items()}


def _to_seconds(t):
    step = np.nanmedian(np.diff(t))
    if step > 1e5:       # nanoseconds (Sensor Logger "time")
        return t / 1e9
    if step > 5:         # milliseconds
        return t / 1000.0
    return t


def load_drive(accel_csv: str, gps_csv: str | None = None, fs: float = 50.0) -> dict:
    a = _read(accel_csv)
    if not all(k in a for k in ("t", "ax", "ay", "az")):
        raise ValueError("motion log needs time and x, y, z acceleration columns")
    t = a["t"]
    t = _to_seconds(t)
    if t[0] > 1e8:                        # epoch time
        t0 = t[0]
    else:
        t0 = 0.0
    g = _read(gps_csv) if gps_csv else a
    gt = g.get("t")
    if gt is not None and gps_csv:
        gt = _to_seconds(gt)
    elif gt is not None:
        gt = t

    tt = np.arange(t[0], t[-1], 1.0 / fs)
    out = {"t": tt - t0, "fs": fs}
    for k in ("ax", "ay", "az"):
        ok = ~np.isnan(a[k])
        out[k] = np.interp(tt, t[ok], a[k][ok])
    # Gravity removed ("linear acceleration", Sensor Logger's Accelerometer.csv)?
    mag = float(np.median(np.sqrt(out["ax"] ** 2 + out["ay"] ** 2 + out["az"] ** 2)))
    out["gravity_free"] = mag < 4.0
    if "lat" in g and "lon" in g and gt is not None:
        ok = ~(np.isnan(g["lat"]) | np.isnan(g["lon"]))
        out["lat"] = np.interp(tt, gt[ok], g["lat"][ok])
        out["lon"] = np.interp(tt, gt[ok], g["lon"][ok])
        if "speed" in g and np.isfinite(g["speed"]).sum() > 2:
            sok = np.isfinite(g["speed"]) & (g["speed"] >= 0)
            out["speed"] = np.interp(tt, gt[sok], g["speed"][sok])
        else:
            lat, lon, ts = g["lat"][ok], g["lon"][ok], gt[ok]
            d = np.array([0.0] + [geo.haversine(lat[i], lon[i], lat[i + 1], lon[i + 1]) for i in range(len(lat) - 1)])
            dt = np.diff(ts, prepend=ts[0])
            sp = np.divide(d, dt, out=np.zeros_like(d), where=dt > 0)
            out["speed"] = np.interp(tt, ts, np.convolve(sp, np.ones(3) / 3, mode="same"))
    return out


def to_csv(drive: dict) -> str:
    keys = [k for k in ("t", "ax", "ay", "az", "lat", "lon", "speed") if k in drive]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(keys)
    for row in zip(*(drive[k] for k in keys)):
        w.writerow([f"{v:.6f}" if k in ("lat", "lon") else f"{v:.4f}" for k, v in zip(keys, row)])
    return buf.getvalue()
