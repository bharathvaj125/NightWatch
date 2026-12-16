"""Stopping physics, as Indian road design uses it (IRC:66, IRC:SP:23, IRC:73, IRC:99)."""
from __future__ import annotations

import math

from .. import config


def friction(v_kmh: float, wet: bool = False) -> float:
    tab = config.FRICTION_TABLE
    if v_kmh <= tab[0][0]:
        f = tab[0][1]
    elif v_kmh >= tab[-1][0]:
        f = tab[-1][1]
    else:
        for (v0, f0), (v1, f1) in zip(tab[:-1], tab[1:]):
            if v0 <= v_kmh <= v1:
                f = f0 + (f1 - f0) * (v_kmh - v0) / (v1 - v0)
                break
    return f * (config.WET_FRICTION_FACTOR if wet else 1.0)


def stopping_distance(v_kmh: float, reaction_s: float | None = None, wet: bool = False) -> float:
    """IRC stopping sight distance: 0.278 V t + V^2 / (254 f), metres."""
    t = config.REACTION_TIME_S if reaction_s is None else reaction_s
    return 0.278 * v_kmh * t + v_kmh ** 2 / (254 * friction(v_kmh, wet))


def speed_to_stop_within(distance_m: float, reaction_s: float | None = None, wet: bool = False) -> float:
    """Highest speed (km/h) from which a driver can stop within distance_m."""
    lo, hi = 0.0, 200.0
    for _ in range(50):
        mid = (lo + hi) / 2
        if stopping_distance(mid, reaction_s, wet) <= distance_m:
            lo = mid
        else:
            hi = mid
    return lo


def speed_to_slow_within(distance_m: float, target_kmh: float, decel: float | None = None,
                         reaction_s: float | None = None) -> float:
    """Highest speed from which a driver who first sees a hump at distance_m
    can slow to target_kmh at a comfortable deceleration."""
    a = config.HUMP_DECEL if decel is None else decel
    t = config.REACTION_TIME_S if reaction_s is None else reaction_s
    vt = target_kmh / 3.6
    lo, hi = vt, 60.0
    for _ in range(50):
        v = (lo + hi) / 2
        need = v * t + max(0.0, v * v - vt * vt) / (2 * a)
        if need <= distance_m:
            lo = v
        else:
            hi = v
    return lo * 3.6


def curve_speed(radius_m: float) -> float:
    """IRC:73 design speed for a curve: v = sqrt(127 R (e + f))."""
    if not math.isfinite(radius_m):
        return float("inf")
    return math.sqrt(127 * radius_m * (config.CURVE_SUPERELEVATION + config.CURVE_SIDE_FRICTION))


def seeing_distance(conspicuity: float | None, glare: bool = False, lit: bool = False) -> float:
    """Night seeing distance of a vehicle rear from its returned light.

    conspicuity = returned light relative to a compliant rear (1.0 = compliant).
    Light falls with the square of distance on the way out and back, so the
    distance at which a fixed threshold is crossed scales with its fourth root."""
    if lit:
        return 250.0  # ASSUMPTION: a lit stretch shows a dark truck by streetlight
    if conspicuity is None or conspicuity <= 0:
        d = config.SEEING_DARK_M
    else:
        d = max(config.SEEING_DARK_M, config.SEEING_COMPLIANT_M * conspicuity ** 0.25)
    return d * (config.GLARE_FACTOR if glare else 1.0)
