"""Legal speed limits by vehicle type and road type (km/h).

From MoRTH notification S.O. 1522(E), 6 April 2018, as reproduced in
secondary sources. CHECK THE GAZETTE before quoting. States and districts
may set lower limits, and the posted sign always wins.
"""
from __future__ import annotations

ROAD_TYPES = ("expressway", "four_lane", "urban", "other")

LEGAL = {
    "car": {"label": "Car (up to 8 passenger seats)", "expressway": 120, "four_lane": 100, "urban": 70, "other": 70},
    "bus": {"label": "Bus (9 or more passenger seats)", "expressway": 100, "four_lane": 90, "urban": 60, "other": 60},
    "goods": {"label": "Goods vehicle", "expressway": 80, "four_lane": 80, "urban": 60, "other": 60},
    "motorcycle": {"label": "Motorcycle", "expressway": 80, "four_lane": 80, "urban": 60, "other": 60},
    "quadricycle": {"label": "Quadricycle", "expressway": None, "four_lane": 60, "urban": 50, "other": 50},
    "three_wheeler": {"label": "Three-wheeler", "expressway": None, "four_lane": 50, "urban": 50, "other": 50},
}

SOURCE = "MoRTH S.O. 1522(E), 6 Apr 2018 (from secondary sources; verify in the gazette)"

# Driver-app vehicle type -> vision vehicle class.
VISION_CLASS = {"car": "car", "bus": "heavy", "goods": "heavy", "motorcycle": "two_wheeler",
                "quadricycle": "car", "three_wheeler": "three_wheeler"}


def legal_limit(vehicle: str, road_type: str):
    row = LEGAL.get(vehicle)
    if row is None:
        raise ValueError(f"unknown vehicle type {vehicle}")
    if road_type not in ROAD_TYPES:
        road_type = "other"
    return row[road_type]
