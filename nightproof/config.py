"""Central settings for NightProof.

Every number that is an assumption (not measured by us, not from a verified
standard) is marked ASSUMPTION so it is easy to find and replace once the
team has calibrated it in the field.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

BRAND = os.environ.get("NIGHTPROOF_BRAND", "NightProof")

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RESULTS = ROOT / "results"
WEB = ROOT / "web"
RULES = ROOT / "rules"
CONFIG_DIR = ROOT / "config"
DB_PATH = Path(os.environ.get("NIGHTPROOF_DB", str(DATA / "nightproof.db")))
MEDIA_DIR = Path(os.environ.get("NIGHTPROOF_MEDIA", str(DATA / "media")))

# ---------------------------------------------------------------- vision ---

# Expected tape-to-plate brightness ratio for GENUINE tape, by tape colour,
# in luminance terms, at the same distance and angle.
# ASSUMPTION (prior): genuine red ~ 0.27 of white and yellow ~ 0.67 of white,
# taken from the ratio of the minimum coefficients quoted for the Noida test
# (red 120, yellow 300, white 450). The plate film's own class is not
# published, so these priors MUST be replaced by config/calibration.json,
# written by scripts/calibrate.py from reference-card shots.
DEFAULT_EXPECTED_RATIO = {"red": 0.27, "yellow": 0.67, "white": 1.0}

# Verdict bands on the 0-100 score.
PASS_SCORE = 70
WARN_SCORE = 40

# A tape segment counts as fully performing at this share of genuine.
# Below FAKE_SHARE it is reported as fake or badly worn.
FAKE_SHARE = 0.5
# A pair is scored only if the torch really changed the picture (linear light, 0 to 1) and at least this share of the
# plate's light came from the torch. Daylight photos, single photos and the same photo twice are refused.
MIN_TORCH_CHANGE = 0.02
MIN_PLATE_RETURN = 0.4

# Vehicle classes: physical rear width, what the rear must carry.
# required_cover: share of rear width that rear marking must cover.
# ASSUMPTION: 0.8 for heavy vehicles follows the ECE R48 contour-marking rule
# that AIS-090 is based on; check the AIS-090 text before quoting.
VEHICLE_CLASSES = {
    "heavy": {"label": "Truck, bus or trailer", "rear_width_m": 2.45, "rear_height_m": 2.6,
              "required_cover": 0.8, "required_reflectors": 0},
    "tractor": {"label": "Tractor or trolley", "rear_width_m": 2.0, "rear_height_m": 1.4,
                "required_cover": 0.5, "required_reflectors": 2},
    "three_wheeler": {"label": "Auto or e-rickshaw", "rear_width_m": 1.1, "rear_height_m": 1.2,
                      "required_cover": 0.3, "required_reflectors": 2},
    "car": {"label": "Car or van", "rear_width_m": 1.7, "rear_height_m": 1.0,
            "required_cover": 0.0, "required_reflectors": 2},
    "two_wheeler": {"label": "Motorcycle or scooter", "rear_width_m": 0.7, "rear_height_m": 0.6,
                    "required_cover": 0.0, "required_reflectors": 1},
}

# HSRP plate sizes (metres). Two-line rear plates on heavy vehicles are
# 340 x 200 mm; one-line plates 500 x 120 mm; two-wheeler 200 x 100 mm.
PLATE_SIZES = {"two_line": (0.34, 0.20), "one_line": (0.50, 0.12), "two_wheeler": (0.20, 0.10)}

# A reflector of this many plate-areas counts as one full reflector
# for classes judged by reflector count. ASSUMPTION.
REFLECTOR_MIN_PLATE_AREAS = 0.08

# -------------------------------------------------------------- seeing ---

# ASSUMPTION: distance at which a driver on low beam first notices a vehicle
# rear with fully compliant tape, clear night, no glare. Replace with the
# team's human-versus-camera check. Seeing distance scales with the fourth
# root of returned light (light falls with distance squared both ways).
SEEING_COMPLIANT_M = 250.0
# ASSUMPTION: a truck rear with no working tape, low beam, clear weather.
SEEING_DARK_M = 55.0
# ASSUMPTION: oncoming glare halves the detection distance.
GLARE_FACTOR = 0.5

# ---------------------------------------------------------- safe speed ---

# IRC:66 / IRC:SP:23 design values.
REACTION_TIME_S = 2.5
# Longitudinal friction by design speed (km/h -> f), IRC:66.
FRICTION_TABLE = [(20, 0.40), (30, 0.40), (40, 0.38), (50, 0.37), (60, 0.36), (65, 0.36),
                  (80, 0.35), (100, 0.35), (120, 0.35)]
WET_FRICTION_FACTOR = 0.75  # ASSUMPTION for rain
# Comfortable deceleration used to slow for a hump (m/s^2). ASSUMPTION.
HUMP_DECEL = 2.5
# IRC:99 hump: 3.7 m wide, 0.10 m high, for a 25 km/h crossing speed.
HUMP_CROSSING_KMH = 25.0
# Distance a marked hump with a warning sign is seen from at night (m). ASSUMPTION.
HUMP_SEEN_MARKED_M = 120.0
HUMP_SEEN_UNMARKED_M = 35.0
# Curve: v = sqrt(127 R (e + f)), IRC:73 design values.
CURVE_SUPERELEVATION = 0.07
CURVE_SIDE_FRICTION = 0.15
# Surface speed caps by condition (km/h). ASSUMPTION, to be replaced by a
# published IRI-to-speed relation.
SURFACE_CAP_KMH = {"smooth": None, "rough": 60.0, "potholed": 40.0}

STRETCH_M = 200.0

# ------------------------------------------------------------- reports ---

DUPLICATE_RADIUS_M = 30.0
DUPLICATE_HASH_BITS = 12  # max Hamming distance of 64-bit dHash
ON_ROAD_MAX_M = 40.0
REPORT_MAX_AGE_S = 15 * 60


def load_calibration() -> dict:
    """Return the calibrated expected ratios, or the priors if not calibrated."""
    path = CONFIG_DIR / "calibration.json"
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
        ratios = {**DEFAULT_EXPECTED_RATIO, **data.get("expected_ratio", {})}
        return {"expected_ratio": ratios, "calibrated": True, "source": data.get("source", str(path)),
                "n": data.get("n")}
    return {"expected_ratio": dict(DEFAULT_EXPECTED_RATIO), "calibrated": False,
            "source": "prior (not yet calibrated)", "n": 0}
