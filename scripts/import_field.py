"""Bring field photos into data/samples and write labels.csv.

    python scripts/import_field.py <folder with the photos> [--phone "Redmi Note 13"] [--condition dark]

Two kinds of files are understood:
  1. Saved by the Drive app's Check my tape: np_<time>_<yes|no>_<class>_flash.jpg / _noflash.jpg. Labels come from the name.
  2. Plain camera photos, taken in strict order (torch ON, then torch OFF, for each vehicle). They are paired by
     time taken; labels are left blank for a person to fill in. Rows without a label are not evaluated.

Then run: python scripts/run_eval.py --field-only
The label must be what a person saw up close, never what the app said.
"""
import argparse
import csv
import re
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps

SAMPLES = Path(__file__).resolve().parents[1] / "data" / "samples"
APP = re.compile(r"np_(\d+)_(yes|no)_([a-z-]+)_(flash|noflash)", re.I)


def taken(p):
    try:
        ex = Image.open(p).getexif()
        return str(ex.get_ifd(0x8769).get(0x9003) or ex.get(0x0132) or ""), p.stat().st_mtime, p.name
    except Exception:
        return "", p.stat().st_mtime, p.name


def put(src, name):
    """Upright, at most 2400 px wide, no EXIF (drops GPS and phone details)."""
    im = ImageOps.exif_transpose(Image.open(src)).convert("RGB")
    im.thumbnail((2400, 2400))
    ok, buf = cv2.imencode(".jpg", np.asarray(im)[:, :, ::-1], [cv2.IMWRITE_JPEG_QUALITY, 92])
    (SAMPLES / name).write_bytes(buf.tobytes())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--phone", default="")
    ap.add_argument("--condition", default="dark")
    a = ap.parse_args()
    files = [p for p in Path(a.folder).iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png")]
    pairs, plain = {}, []
    for p in files:
        m = APP.search(p.name)
        if m:
            pairs.setdefault(m.group(1), {"yes": m.group(2).lower(), "class": m.group(3).replace("-", "_")})[m.group(4).lower()] = p
        else:
            plain.append(p)
    todo = [(v["flash"], v["noflash"], v["class"], v["yes"]) for _, v in sorted(pairs.items()) if "flash" in v and "noflash" in v]
    plain.sort(key=taken)
    if len(plain) % 2:
        raise SystemExit(f"{len(plain)} plain photos: need an even number (torch ON, then torch OFF, per vehicle)")
    todo += [(plain[i], plain[i + 1], "heavy", "") for i in range(0, len(plain), 2)]
    if not todo:
        raise SystemExit("no photo pairs found")
    lab, rows = SAMPLES / "labels.csv", []
    cols = ["id", "flash", "noflash", "vehicle_class", "compliant", "condition", "phone", "notes"]
    if lab.exists():
        rows = list(csv.DictReader(open(lab, encoding="utf-8")))
    n0 = len(rows)
    for k, (fl, nf, vc, ok) in enumerate(todo, n0 + 1):
        i = f"t{k:03d}"
        put(fl, f"{i}_flash.jpg"); put(nf, f"{i}_noflash.jpg")
        rows.append(dict(zip(cols, [i, f"{i}_flash.jpg", f"{i}_noflash.jpg", vc, ok, a.condition, a.phone, fl.name])))
    with open(lab, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, cols); w.writeheader(); w.writerows(rows)
    blank = sum(not r["compliant"] for r in rows)
    print(f"added {len(todo)} pairs, {len(rows)} in total" + (f"; {blank} still need yes/no in labels.csv" if blank else ""))


if __name__ == "__main__":
    main()
