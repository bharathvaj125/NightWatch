"""The hazard ledger: one table every part of NightProof writes to.

A hazard has a place, evidence, the authority that owns it, its effect on
the safe speed and a status. It closes only when a later MEASUREMENT shows
it fixed, never because someone ticked a box.
"""
from __future__ import annotations

import json
import math
import sqlite3
import threading
import time
from collections import OrderedDict
from pathlib import Path

from .. import config, geo
from .routing import route_owner

SCHEMA = """
CREATE TABLE IF NOT EXISTS routes (
  id TEXT PRIMARY KEY, name TEXT, road_type TEXT, authority_json TEXT, posted_kmh REAL,
  line_json TEXT, lit_json TEXT, demo INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS hazards (
  id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, title TEXT, lat REAL, lon REAL, route_id TEXT,
  chainage_m REAL, side TEXT, status TEXT, priority REAL, owner_json TEXT, attrs_json TEXT,
  reports INTEGER DEFAULT 1, sources TEXT DEFAULT '', created_at REAL, updated_at REAL,
  closed_at REAL, demo INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS evidence (
  id INTEGER PRIMARY KEY AUTOINCREMENT, hazard_id INTEGER, source TEXT, lat REAL, lon REAL, ts REAL,
  media TEXT, measurement_json TEXT, checks_json TEXT, reporter_id TEXT, phash TEXT, purpose TEXT,
  demo INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, hazard_id INTEGER, ts REAL, action TEXT, actor TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS reporters (
  id TEXT PRIMARY KEY, public_key TEXT, trust REAL DEFAULT 0.5, confirmed INTEGER DEFAULT 0,
  rejected INTEGER DEFAULT 0, created_at REAL);
CREATE TABLE IF NOT EXISTS speeds (
  route_id TEXT, stretch_index INTEGER, kmh REAL, ts REAL, night INTEGER);
CREATE TABLE IF NOT EXISTS roughness (
  route_id TEXT, stretch_index INTEGER, value REAL, class TEXT, ts REAL, source TEXT);
CREATE INDEX IF NOT EXISTS ix_haz_kind ON hazards(kind, status);
CREATE INDEX IF NOT EXISTS ix_ev_haz ON evidence(hazard_id);
CREATE INDEX IF NOT EXISTS ix_speeds_route ON speeds(route_id, night);
CREATE INDEX IF NOT EXISTS ix_haz_route ON hazards(route_id, status);
"""

STATUSES = ["open", "confirmed", "assigned", "fix_reported", "closed", "reopened", "rejected"]
# Status changes an officer may make by hand. "closed" is not one of them.
MANUAL = {"open": {"assigned", "rejected"}, "confirmed": {"assigned", "rejected"},
          "assigned": {"fix_reported", "rejected"}, "reopened": {"assigned"},
          "fix_reported": {"assigned"}}

KIND_TITLES = {
    "dark_vehicle": "Dark heavy vehicle stopped", "hump": "Speed breaker", "pothole": "Pothole",
    "surface": "Rough surface", "tape_fail": "Vehicle failed the tape check", "obstruction": "Obstruction",
    "missing_sign": "Missing or damaged sign", "damaged_road": "Damaged road", "other": "Other hazard",
}
SEVERITY = {"dark_vehicle": 1.0, "obstruction": 0.9, "hump": 0.6, "pothole": 0.6, "damaged_road": 0.5,
            "surface": 0.4, "missing_sign": 0.4, "tape_fail": 0.5, "other": 0.3}


class Ledger:
    def __init__(self, path=None):
        self.path = Path(path or config.DB_PATH)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()
        self._routes = None  # parsed routes with bounding boxes, rebuilt when a route is added
        self.cache = OrderedDict()  # derived results keyed by (what, ..., version), least recently used first

    @property
    def version(self) -> int:
        """Grows with every row written, so derived results can be cached safely."""
        return self.conn.total_changes

    # ------------------------------------------------------------ routes
    def add_route(self, route: dict, demo: bool = False):
        with self._lock:
            self.conn.execute(
                "INSERT OR REPLACE INTO routes VALUES (?,?,?,?,?,?,?,?)",
                (route["id"], route["name"], route.get("road_type", "other"), json.dumps(route.get("authority", {})),
                 route.get("posted_kmh"), json.dumps(route["line"]), json.dumps(route.get("lit_ranges", [])), int(demo)))
            self.conn.commit()
            self._routes = None

    def _load_routes(self):
        if self._routes is None:
            rows = self.conn.execute("SELECT * FROM routes ORDER BY rowid").fetchall()
            out = []
            for r in rows:
                line = [tuple(p) for p in json.loads(r["line_json"])]
                lats, lons = [p[0] for p in line], [p[1] for p in line]
                out.append(({"id": r["id"], "name": r["name"], "road_type": r["road_type"],
                             "authority": json.loads(r["authority_json"] or "{}"), "posted_kmh": r["posted_kmh"],
                             "line": [list(p) for p in line], "lit_ranges": json.loads(r["lit_json"] or "[]"),
                             "demo": bool(r["demo"])}, line, (min(lats), min(lons), max(lats), max(lons))))
            self._routes = out
        return self._routes

    def routes(self) -> list:
        return [dict(r) for r, _, _ in self._load_routes()]

    def route(self, route_id):
        return next((dict(r) for r, _, _ in self._load_routes() if r["id"] == route_id), None)

    def nearest_route(self, lat, lon, max_m=None):
        """Closest road to a point. Roads whose bounding box is already further
        away than the best match so far are skipped, so a state-wide network
        stays fast."""
        def box_gap(b):
            dlat = max(b[0] - lat, 0.0, lat - b[2]) * 111320.0
            dlon = max(b[1] - lon, 0.0, lon - b[3]) * 111320.0 * math.cos(math.radians(lat))
            return math.hypot(dlat, dlon)
        best = (None, float("inf"), 0.0, 0)
        for r, line, box in sorted(self._load_routes(), key=lambda t: box_gap(t[2])):
            if box_gap(box) > best[1]:
                break
            ch, off, side = geo.project(line, lat, lon)
            if off < best[1]:
                best = (dict(r), off, ch, side)
        if max_m is not None and best[1] > max_m:
            return None, best[1], None, None
        return best

    # ----------------------------------------------------------- hazards
    def _event(self, hid, action, actor="system", note=""):
        self.conn.execute("INSERT INTO events (hazard_id, ts, action, actor, note) VALUES (?,?,?,?,?)",
                          (hid, time.time(), action, actor, note))

    def _priority(self, kind, attrs, route, reports):
        sev = SEVERITY.get(kind, 0.3)
        if kind == "dark_vehicle" and attrs.get("conspicuity") is not None:
            sev = max(0.1, 1.0 - min(1.0, float(attrs["conspicuity"])))
        if kind == "hump" and attrs.get("marked"):
            sev = 0.2
        v = float((route or {}).get("posted_kmh") or 60)
        return round(sev * (v / 100.0) ** 2 * (1 + 0.25 * (reports - 1)) * 100, 1)

    def report(self, kind, lat, lon, source, measurement=None, attrs=None, media=None, checks=None,
               reporter_id=None, phash=None, demo=False, ts=None, title=None, merge=True):
        """Add evidence of a hazard. Merges into an open hazard of the same kind
        within DUPLICATE_RADIUS_M (and, for photos, a similar image)."""
        attrs = dict(attrs or {})
        ts = ts or time.time()
        with self._lock:
            route, off, ch, side = self.nearest_route(lat, lon)
            merged_into, same_image = (None, False)
            if merge:
                merged_into, same_image = self._find_duplicate(kind, lat, lon, phash)
            if merged_into:
                hid = merged_into["id"]
                srcs = set(filter(None, merged_into["sources"].split(",")))
                key = f"{source}:{reporter_id or ''}"
                new_source = key not in srcs and not same_image
                if not same_image:
                    srcs.add(key)
                reports = merged_into["reports"] + 1
                status = merged_into["status"]
                old_attrs = json.loads(merged_into["attrs_json"] or "{}")
                old_attrs.update({k: v for k, v in attrs.items() if v is not None})
                if status == "open" and new_source and len(srcs) >= 2:
                    status = "confirmed"
                    self._event(hid, "confirmed", "system", f"second independent source: {source}")
                self.conn.execute(
                    "UPDATE hazards SET reports=?, sources=?, status=?, attrs_json=?, priority=?, updated_at=? WHERE id=?",
                    (reports, ",".join(sorted(srcs)), status, json.dumps(old_attrs),
                     self._priority(kind, old_attrs, route, reports), ts, hid))
                self._event(hid, "merged", source, f"report #{reports}" + (" (same photo re-uploaded)" if same_image else ""))
            else:
                if side is not None and "side" not in attrs:
                    attrs["side"] = "left" if side < 0 else "right"
                owner = route_owner(kind, route)
                cur = self.conn.execute(
                    "INSERT INTO hazards (kind, title, lat, lon, route_id, chainage_m, side, status, priority, owner_json, "
                    "attrs_json, reports, sources, created_at, updated_at, demo) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (kind, title or KIND_TITLES.get(kind, kind), lat, lon, route["id"] if route and off < 80 else None,
                     ch if route and off < 80 else None, attrs.get("side"), "open",
                     self._priority(kind, attrs, route, 1), json.dumps(owner), json.dumps(attrs), 1,
                     f"{source}:{reporter_id or ''}", ts, ts, int(demo)))
                hid = cur.lastrowid
                self._event(hid, "created", source, owner.get("primary", ""))
            self.conn.execute(
                "INSERT INTO evidence (hazard_id, source, lat, lon, ts, media, measurement_json, checks_json, reporter_id, "
                "phash, purpose, demo) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (hid, source, lat, lon, ts, media, json.dumps(measurement or {}), json.dumps(checks or []),
                 reporter_id, phash, "report", int(demo)))
            self.conn.commit()
            return hid, merged_into is not None

    def _find_duplicate(self, kind, lat, lon, phash):
        """Same kind within DUPLICATE_RADIUS_M is the same hazard. Returns
        (row, same_image): same_image marks a re-upload of a photo already
        on file, which must not count as an independent confirmation."""
        rows = self.conn.execute(
            "SELECT * FROM hazards WHERE kind=? AND status NOT IN ('closed','rejected')", (kind,)).fetchall()
        for r in rows:
            if geo.haversine(lat, lon, r["lat"], r["lon"]) > config.DUPLICATE_RADIUS_M:
                continue
            same = False
            if phash:
                hashes = [e["phash"] for e in self.conn.execute(
                    "SELECT phash FROM evidence WHERE hazard_id=? AND phash IS NOT NULL", (r["id"],))]
                same = bool(hashes) and min(_hamming(phash, h) for h in hashes) <= config.DUPLICATE_HASH_BITS
            return r, same
        return None, False

    def hazards(self, status=None, kind=None, route_id=None, active_only=False, limit=500) -> list:
        q, args = "SELECT * FROM hazards WHERE 1=1", []
        if status:
            q += " AND status=?"
            args.append(status)
        if kind:
            q += " AND kind=?"
            args.append(kind)
        if route_id:
            q += " AND route_id=?"
            args.append(route_id)
        if active_only:
            q += " AND status NOT IN ('closed','rejected')"
        q += " ORDER BY priority DESC, updated_at DESC LIMIT ?"
        args.append(limit)
        return [self._row(r) for r in self.conn.execute(q, args).fetchall()]

    def hazard(self, hid) -> dict | None:
        r = self.conn.execute("SELECT * FROM hazards WHERE id=?", (hid,)).fetchone()
        if not r:
            return None
        h = self._row(r)
        h["evidence"] = [dict(e, measurement=json.loads(e["measurement_json"] or "{}"),
                              checks=json.loads(e["checks_json"] or "[]"))
                         for e in map(dict, self.conn.execute("SELECT * FROM evidence WHERE hazard_id=? ORDER BY ts", (hid,)))]
        for e in h["evidence"]:
            e.pop("measurement_json", None)
            e.pop("checks_json", None)
        h["events"] = [dict(e) for e in self.conn.execute("SELECT * FROM events WHERE hazard_id=? ORDER BY ts", (hid,))]
        return h

    @staticmethod
    def _row(r) -> dict:
        d = dict(r)
        d["owner"] = json.loads(d.pop("owner_json") or "{}")
        d["attrs"] = json.loads(d.pop("attrs_json") or "{}")
        d["demo"] = bool(d["demo"])
        return d

    def set_status(self, hid, status, actor="officer", note=""):
        with self._lock:
            h = self.hazard(hid)
            if h is None:
                raise KeyError(hid)
            if status == "closed":
                raise PermissionError("A hazard closes only through verify_fix with a new measurement.")
            allowed = MANUAL.get(h["status"], set())
            if status not in allowed:
                raise ValueError(f"cannot move from {h['status']} to {status}")
            self.conn.execute("UPDATE hazards SET status=?, updated_at=? WHERE id=?", (status, time.time(), hid))
            self._event(hid, status, actor, note)
            if status == "rejected":
                self._trust_update(hid, confirmed=False)
            self.conn.commit()
            return self.hazard(hid)

    def verify_fix(self, hid, source, measurement: dict, fixed: bool, media=None, lat=None, lon=None, note=""):
        """Record a re-measurement. Only this can close a hazard."""
        with self._lock:
            h = self.hazard(hid)
            if h is None:
                raise KeyError(hid)
            ts = time.time()
            self.conn.execute(
                "INSERT INTO evidence (hazard_id, source, lat, lon, ts, media, measurement_json, checks_json, reporter_id, "
                "phash, purpose) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (hid, source, lat or h["lat"], lon or h["lon"], ts, media, json.dumps(measurement), "[]", None, None,
                 "verify"))
            if fixed:
                self.conn.execute("UPDATE hazards SET status='closed', closed_at=?, updated_at=? WHERE id=?", (ts, ts, hid))
                self._event(hid, "closed", source, note or "re-measurement shows it fixed")
                self._trust_update(hid, confirmed=True)
            else:
                new = "reopened" if h["status"] == "fix_reported" else h["status"]
                self.conn.execute("UPDATE hazards SET status=?, updated_at=? WHERE id=?", (new, ts, hid))
                self._event(hid, "still_there", source, note or "re-measurement shows it is not fixed")
            self.conn.commit()
            return self.hazard(hid)

    # ---------------------------------------------------------- reporters
    def reporter(self, rid, public_key=None):
        r = self.conn.execute("SELECT * FROM reporters WHERE id=?", (rid,)).fetchone()
        if r is None and public_key is not None:
            self.conn.execute("INSERT INTO reporters (id, public_key, created_at) VALUES (?,?,?)",
                              (rid, public_key, time.time()))
            self.conn.commit()
            r = self.conn.execute("SELECT * FROM reporters WHERE id=?", (rid,)).fetchone()
        return dict(r) if r else None

    def _trust_update(self, hid, confirmed: bool):
        for (rid,) in self.conn.execute(
                "SELECT DISTINCT reporter_id FROM evidence WHERE hazard_id=? AND reporter_id IS NOT NULL", (hid,)):
            col = "confirmed" if confirmed else "rejected"
            self.conn.execute(f"UPDATE reporters SET {col}={col}+1 WHERE id=?", (rid,))
            r = self.conn.execute("SELECT confirmed, rejected FROM reporters WHERE id=?", (rid,)).fetchone()
            if r:
                trust = (r["confirmed"] + 1) / (r["confirmed"] + r["rejected"] + 2)  # Laplace
                self.conn.execute("UPDATE reporters SET trust=? WHERE id=?", (trust, rid))

    # ------------------------------------------------------- speeds etc.
    def add_speeds(self, rows):
        with self._lock:
            self.conn.executemany("INSERT INTO speeds VALUES (?,?,?,?,?)", rows)
            self.conn.commit()

    def speeds_by_stretch(self, route_id, night=True) -> dict:
        out = {}
        for r in self.conn.execute("SELECT stretch_index, kmh FROM speeds WHERE route_id=? AND night=?",
                                   (route_id, int(night))):
            out.setdefault(r["stretch_index"], []).append(r["kmh"])
        return out

    def add_roughness(self, rows):
        with self._lock:
            self.conn.executemany("INSERT INTO roughness VALUES (?,?,?,?,?,?)", rows)
            self.conn.commit()

    def roughness_by_stretch(self, route_id) -> dict:
        out = {}
        for r in self.conn.execute(
                "SELECT stretch_index, AVG(value) v, COUNT(*) n FROM roughness WHERE route_id=? GROUP BY stretch_index",
                (route_id,)):
            out[r["stretch_index"]] = {"value": r["v"], "n": r["n"]}
        return out

    def stats(self) -> dict:
        c = self.conn
        by_status = {r[0]: r[1] for r in c.execute("SELECT status, COUNT(*) FROM hazards GROUP BY status")}
        by_kind = {r[0]: r[1] for r in c.execute(
            "SELECT kind, COUNT(*) FROM hazards WHERE status NOT IN ('closed','rejected') GROUP BY kind")}
        return {"by_status": by_status, "active_by_kind": by_kind,
                "evidence": c.execute("SELECT COUNT(*) FROM evidence").fetchone()[0],
                "demo_rows": c.execute("SELECT COUNT(*) FROM hazards WHERE demo=1").fetchone()[0]}


def _hamming(a: str, b: str) -> int:
    return bin(int(a, 16) ^ int(b, 16)).count("1")
