"""Replace the prior genuine-tape ratios with measured ones.

    python scripts/calibrate.py data/samples/calibration/

The folder holds flash / no-flash pairs of vehicles whose tape is KNOWN genuine
(new AIS-090 tape, or tape that passed the reference-card test), named
<id>_flash.jpg and <id>_noflash.jpg. For each pair the script measures
tape brightness / plate brightness per colour and writes the median to
config/calibration.json, which the rear check then uses.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from nightproof import config  # noqa: E402
from nightproof.vision import check_vehicle  # noqa: E402


def main(folder):
    folder = Path(folder)
    ratios = {"red": [], "yellow": [], "white": []}
    flat = {"expected_ratio": {"red": 1.0, "yellow": 1.0, "white": 1.0}, "calibrated": True, "source": "raw"}
    used = 0
    for fl in sorted(folder.glob("*_flash.jpg")):
        nf = fl.with_name(fl.name.replace("_flash", "_noflash"))
        r = check_vehicle(str(fl), str(nf) if nf.exists() else None, calibration=flat, annotate=False)
        if not r["plate"] or r["plate"]["clipped"] > 0.2:
            print(f"skip {fl.name}: plate not found or saturated")
            continue
        used += 1
        for s in r["segments"]:
            if s["role"] == "tape" and s["clipped"] < 0.2:
                ratios[s["colour"]].append(s["lum"] / r["plate"]["lum"])
    out = {k: round(float(np.median(v)), 3) for k, v in ratios.items() if len(v) >= 3}
    if not out:
        sys.exit("Not enough unsaturated tape segments (need 3 per colour). Shoot from further away or lower exposure.")
    data = {"expected_ratio": out, "n": {k: len(v) for k, v in ratios.items()}, "vehicles": used,
            "source": f"{folder} ({time.strftime('%Y-%m-%d')})"}
    (config.CONFIG_DIR / "calibration.json").write_text(json.dumps(data, indent=1))
    print("wrote config/calibration.json:", data)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else ROOT / "data" / "samples" / "calibration")
