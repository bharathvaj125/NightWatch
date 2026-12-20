"""Fast checks of each module on synthetic inputs.  Run: python -m pytest -q"""
import json
import time

import numpy as np
import pytest

from nightproof import config, geo
from nightproof.ledger import Ledger
from nightproof.speed import physics
from nightproof.synth import card_scene, drive_log, rear_scene
from nightproof.vibration import analyse
from nightproof.vision import check_tape, check_vehicle


# ------------------------------------------------------------ M1 vision
@pytest.mark.parametrize("kw,verdict", [
    (dict(tape="genuine"), "PASS"),
    (dict(tape="fake"), "FAIL"),
    (dict(tape="none"), "FAIL"),
    (dict(tape="worn"), "WARN"),
])
def test_rear_check_verdicts(kw, verdict):
    nf, fl, _ = rear_scene(**kw, seed=3)
    r = check_vehicle(fl, nf, annotate=False)
    assert r["verdict"] == verdict, (r["score"], r["reasons"])


@pytest.mark.parametrize("name", sorted(p.name for p in (config.ROOT / "data" / "real").glob("*.jpg")))
def test_real_photos_without_a_torch_pair_are_refused(name):
    """Real Indian road photos: one photo, or the same photo twice, must never get a score."""
    im = (config.ROOT / "data" / "real" / name).read_bytes()
    for noflash in (None, im):
        r = check_vehicle(im, noflash, annotate=False)
        assert r["score"] is None and r["verdict"] == "RETAKE"


def test_daylight_pair_is_refused():
    nf, fl, _ = rear_scene(seed=3)
    day = np.clip(np.maximum(nf, fl).astype(int) + 60, 0, 255).astype(np.uint8)
    dim = np.clip(day * 0.97, 0, 255).astype(np.uint8)
    assert check_vehicle(day, dim, annotate=False)["score"] is None


def test_fake_tape_cannot_pass_on_coverage():
    nf, fl, _ = rear_scene(tape="fake", cover=0.95, seed=4)
    r = check_vehicle(fl, nf, annotate=False)
    assert r["components"]["raw_cover"] > 0.8 and r["score"] < config.WARN_SCORE


def test_plate_found_and_annotated():
    nf, fl, truth = rear_scene(seed=5)
    r = check_vehicle(fl, nf)
    assert r["plate"] is not None and r["_annotated"][:2] == b"\xff\xd8"


def test_reference_card():
    for share, want in ((1.0, "GENUINE"), (0.12, "FAKE OR WORN")):
        a, b = card_scene(share)
        assert check_tape(b, a)["verdict"] == want


# ------------------------------------------------------------ M2 speed
def test_stopping_distance_matches_irc():
    assert abs(physics.stopping_distance(60) - 81) < 3
    assert abs(physics.stopping_distance(100) - 182) < 5
    assert abs(physics.speed_to_stop_within(55) - 46.4) < 1.5


def test_seeing_distance_fourth_root():
    assert physics.seeing_distance(1.0) == pytest.approx(250, rel=0.01)
    assert physics.seeing_distance(0.0) == pytest.approx(55, rel=0.01)
    assert physics.seeing_distance(1 / 16) == pytest.approx(125, rel=0.02)


# ------------------------------------------------------------ M3 ledger
def test_ledger_closes_only_on_measurement(tmp_path):
    L = Ledger(tmp_path / "t.db")
    hid, _ = L.report("pothole", 20.0, 85.0, "vibration", attrs={"peak_g": 0.6})
    hid2, merged = L.report("pothole", 20.00005, 85.0, "citizen")
    assert hid2 == hid and merged and L.hazard(hid)["status"] == "confirmed"
    with pytest.raises(PermissionError):
        L.set_status(hid, "closed", "officer")
    L.set_status(hid, "assigned", "officer")
    L.set_status(hid, "fix_reported", "contractor")
    assert L.verify_fix(hid, "vibration", {}, fixed=False)["status"] == "reopened"
    assert L.verify_fix(hid, "vibration", {}, fixed=True)["status"] == "closed"


def test_signed_report_and_tamper(tmp_path):
    from cryptography.hazmat.primitives.asymmetric import ec
    from nightproof.demo import _photo, _signed_meta
    from nightproof.ledger import check_report
    L = Ledger(tmp_path / "t.db")
    img = _photo("damaged_road", 1)
    meta = _signed_meta(img, 20.0, 85.0, "damaged_road", ec.generate_private_key(ec.SECP256R1()))
    assert check_report(img, meta, L)["accepted"]
    assert not check_report(img, {**meta, "lat": 20.01}, L)["accepted"]


# ------------------------------------------------------------ M4 vibration
def test_vibration_finds_hump_and_pothole():
    line = [(20.0, 85.0), (20.0, 85.04)]
    d = drive_log(line, humps=[1000], potholes=[2500], cruise_kmh=45, seed=2)
    kinds = {(e["kind"], round(geo.haversine(20.0, 85.0, e["lat"], e["lon"]) / 100)) for e in analyse(d)["events"]}
    assert ("hump", 10) in kinds and ("pothole", 25) in kinds


# ------------------------------------------------------------ API
def test_api_smoke(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    monkeypatch.setattr(config, "MEDIA_DIR", tmp_path / "media")
    monkeypatch.setenv("NIGHTPROOF_LLM", "0")
    from nightproof.server import create_app
    app = create_app(tmp_path / "api.db", seed=False)
    routes = json.loads((config.DATA / "demo" / "routes.json").read_text(encoding="utf-8"))["routes"]
    routes = [r for r in routes if r["authority"].get("class") == "PMGSY"]  # the short village road
    app.state.ledger.add_route(routes[0])
    c = TestClient(app)
    assert c.get("/api/config").status_code == 200
    st = c.get("/api/stretches", params={"route": routes[0]["id"]}).json()
    assert len(st) > 10
    lat, lon = st[5]["line"][0]
    assert c.get("/api/advice", params={"lat": lat, "lon": lon}).json()["on_route"]
    r = c.post("/api/copilot", data={"question": "Which dark trucks are stopped?"}).json()
    assert "No data" in r["answer"]
    v = c.get("/api/version").json()
    assert v["last_id"] == 0 and isinstance(v["version"], int)


def test_sign_in_and_office_permissions(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from nightproof import auth
    users = {"users": [
        {"username": "vellore", "name": "PIU Vellore", "role": "owner", "match": "Vellore", "password": auth.hash_password("right-one")},
        {"username": "rto", "name": "RTO", "role": "rto", "password": auth.hash_password("right-one")}]}
    (tmp_path / "users.json").write_text(json.dumps(users), encoding="utf-8")
    monkeypatch.setattr(auth, "USERS_FILE", tmp_path / "users.json")
    monkeypatch.setattr(config, "MEDIA_DIR", tmp_path / "media")
    from nightproof.server import create_app
    app = create_app(tmp_path / "auth.db", seed=False)
    nh = [r for r in json.loads((config.DATA / "demo" / "routes.json").read_text(encoding="utf-8"))["routes"] if "Vellore" in r["authority"]["name"]][0]
    app.state.ledger.add_route(nh)
    lat, lon = nh["line"][3][:2]
    hid, _ = app.state.ledger.report("pothole", lat, lon, "vibration")
    c, url = TestClient(app), f"/api/hazards/{hid}/status"
    assert c.post(url, data={"status": "assigned"}).status_code == 401                      # not signed in
    assert c.post("/api/login", data={"username": "rto", "password": "wrong"}).status_code == 401
    assert c.post("/api/login", data={"username": "rto", "password": "right-one"}).status_code == 200
    assert c.post(url, data={"status": "assigned"}).status_code == 403                      # someone else's road
    c.post("/api/login", data={"username": "vellore", "password": "right-one"})
    assert c.post(url, data={"status": "assigned"}).status_code == 200
    c.post("/api/logout")
    assert c.get("/api/me").json() == {}
    good = auth.make_session("vellore")
    assert auth.read_session(good) and auth.read_session(good[:-1] + ("0" if good[-1] != "0" else "1")) is None


# ------------------------------------------------------------ real-world inputs
def test_blurred_photo_gives_no_score():
    import cv2
    nf, fl, _ = rear_scene(tape="fake", seed=9)
    k = np.zeros((9, 9), np.float32)
    k[4, :] = 1 / 9
    r = check_vehicle(cv2.filter2D(fl, -1, k), cv2.filter2D(nf, -1, k), annotate=False)
    assert r["verdict"] == "NO RULER" and r["score"] is None


def test_sensor_logger_export_without_gravity():
    import csv
    import io
    from nightproof.vibration import load_drive
    from nightproof.vibration.detect import _movavg
    d = drive_log([(20.0, 85.0), (20.0, 85.03)], humps=[900], potholes=[2000], cruise_kmh=45, seed=1)
    a = np.stack([d["ax"], d["ay"], d["az"]], 1)
    lin = a - np.stack([_movavg(a[:, i], d["fs"] * 2) for i in range(3)], 1)
    t0 = 1_765_000_000 * 10 ** 9
    acc, loc = io.StringIO(), io.StringIO()
    w = csv.writer(acc)
    w.writerow(["time", "seconds_elapsed", "z", "y", "x"])
    for i, t in enumerate(d["t"]):
        w.writerow([t0 + int(t * 1e9), f"{t:.4f}", lin[i, 2], lin[i, 1], lin[i, 0]])
    w = csv.writer(loc)
    w.writerow(["time", "seconds_elapsed", "speed", "longitude", "latitude"])
    for i in range(0, len(d["t"]), 50):
        w.writerow([t0 + int(d["t"][i] * 1e9), d["t"][i], d["speed"][i], d["lon"][i], d["lat"][i]])
    drive = load_drive(acc.getvalue(), loc.getvalue())
    assert drive["gravity_free"]
    kinds = {e["kind"] for e in analyse(drive)["events"]}
    assert {"hump", "pothole"} <= kinds


def test_copilot_claude_path_and_fallback(monkeypatch, tmp_path):
    anthropic = pytest.importorskip("anthropic")
    httpx = pytest.importorskip("httpx2")
    from nightproof.copilot import Copilot
    seen = {}

    def reply(req):
        seen["body"] = json.loads(req.content)
        return httpx.Response(200, json={"id": "m", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
                                         "content": [{"type": "text", "text": "No data [CMVR-104]"}],
                                         "stop_reason": "end_turn", "stop_sequence": None,
                                         "usage": {"input_tokens": 1, "output_tokens": 1}})

    real = anthropic.Anthropic
    monkeypatch.setattr(anthropic, "Anthropic", lambda: real(api_key="t", max_retries=0,
                                                             http_client=httpx.Client(transport=httpx.MockTransport(reply))))
    c = Copilot(Ledger(tmp_path / "c.db"))
    monkeypatch.setattr(c, "llm_available", lambda: True)
    r = c.ask("What does rule 104 say?")
    assert r["engine"] == "claude-opus-5-5" and r["citations"] == ["CMVR-104"]
    assert seen["body"]["model"] == "claude-opus-5-5" and seen["body"]["fallbacks"] == "default"
    monkeypatch.setattr(anthropic, "Anthropic", lambda: real(api_key="t", max_retries=0, http_client=httpx.Client(
        transport=httpx.MockTransport(lambda q: httpx.Response(401, json={"type": "error", "error": {"type": "authentication_error", "message": "x"}})))))
    r = c.ask("What does rule 104 say?")
    assert r["engine"] == "offline" and "unavailable" in r["note"]


def test_reporter_id_matches_browser():
    """sign.js hashes JSON.stringify({x, y}) (no spaces); the server must agree or 'My reports' is empty."""
    import hashlib
    from nightproof.ledger.originality import reporter_id
    jwk = {"kty": "EC", "x": "abc", "y": "def"}
    browser = hashlib.sha256('{"x":"abc","y":"def"}'.encode()).hexdigest()[:16]
    assert reporter_id(jwk) == browser
