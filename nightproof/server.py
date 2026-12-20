"""NightProof API and web apps.

    python app.py            -> http://localhost:8000  (Command dashboard)
                                http://localhost:8000/drive/   (driver app)
                                http://localhost:8000/report/  (citizen reports)
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.gzip import GZipMiddleware
from starlette.concurrency import run_in_threadpool

from . import __version__, auth, config, geo, services
from .copilot import Copilot, draft_notice
from .ledger import Ledger, check_report
from .ledger.db import KIND_TITLES
from .speed import LEGAL
from .vibration import load_drive

MAX_UPLOAD = 200 * 1024 * 1024


def create_app(db_path=None, seed: bool | None = None) -> FastAPI:
    app = FastAPI(title=f"{config.BRAND} API", version=__version__)
    app.add_middleware(GZipMiddleware, minimum_size=2048)  # stretch and network JSON shrink ~6x

    @app.middleware("http")
    async def revalidate(request, call_next):
        # Pages, scripts and styles: browsers must check the ETag each time, so a deploy shows at once.
        resp = await call_next(request)
        path = request.url.path
        if not path.startswith("/api/") and (path.endswith((".js", ".css", ".html", ".json", "/")) or "." not in path.rsplit("/", 1)[-1]):
            resp.headers.setdefault("Cache-Control", "no-cache")
        return resp
    ledger = Ledger(db_path)
    copilot = Copilot(ledger)
    app.state.ledger = ledger
    if seed is None:
        seed = os.environ.get("NIGHTPROOF_DEMO", "1") == "1"
    if seed and not ledger.routes():
        from .demo import seed_demo
        seed_demo(ledger)
    if ledger.routes() and os.environ.get("NIGHTPROOF_WARM", "1") == "1":
        # Build the state-wide network views in the background (goods: Command's default, car: Drive's,
        # goods in rain: the guided demo), so the first visitor gets them at once.
        import threading
        threading.Thread(target=lambda: [services.network(ledger, v, wet=w) for v, w in (("goods", False), ("car", False), ("goods", True))],
                         daemon=True).start()

    async def read(f: UploadFile | None):
        if f is None:
            return None
        data = await f.read()
        if len(data) > MAX_UPLOAD:
            raise HTTPException(413, "file too large")
        return data or None

    def box(s):
        return None if not s else [int(v) for v in json.loads(s)]

    # ---------------------------------------------------------- sign-in
    def officer(request: Request) -> dict:
        user = auth.read_session(request.cookies.get(auth.COOKIE))
        if not user:
            raise HTTPException(401, "Sign in to do this.")
        return user

    def own_hazard(hid: int, user: dict) -> dict:
        h = ledger.hazard(hid)
        if not h:
            raise HTTPException(404)
        if not auth.can_act(user, h):
            raise HTTPException(403, f"H{hid} belongs to {h['owner']['primary']}. {user['name']} can read it but not change it.")
        return h

    @app.post("/api/login")
    def login(request: Request, username: str = Form(...), password: str = Form(...)):
        try:
            user = auth.check_login(username, password, request.client.host if request.client else "")
        except PermissionError as e:
            raise HTTPException(429, str(e))
        if not user:
            raise HTTPException(401, "Wrong username or password.")
        resp = JSONResponse(auth.public(user))
        https = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
        resp.set_cookie(auth.COOKIE, auth.make_session(user["username"]), max_age=auth.SESSION_S, httponly=True, samesite="lax", secure=https)
        return resp

    @app.post("/api/logout")
    def logout():
        resp = JSONResponse({"ok": True})
        resp.delete_cookie(auth.COOKIE)
        return resp

    @app.get("/api/me")
    def me(request: Request):
        user = auth.read_session(request.cookies.get(auth.COOKIE))
        return auth.public(user) if user else {}

    # ----------------------------------------------------------- basics
    @app.get("/api/config")
    def cfg():
        cal = config.load_calibration()
        return {"brand": config.BRAND, "version": __version__, "vehicle_classes": config.VEHICLE_CLASSES,
                "legal": LEGAL, "calibration": cal, "kinds": KIND_TITLES,
                "copilot_engine": "claude" if copilot.llm_available() else "offline",
                "demo_rows": (demo := ledger.stats()["demo_rows"]), "demo_logins": auth.demo_logins() if demo else None}

    @app.get("/api/stats")
    def stats():
        return ledger.stats()

    @app.get("/api/version")
    def version():
        # Cheap change marker: Command polls it to show new reports within seconds.
        with ledger._lock:
            last = ledger.conn.execute("SELECT COALESCE(MAX(id), 0) FROM hazards").fetchone()[0]
        return {"version": ledger.version, "last_id": last}

    @app.get("/api/routes")
    def routes():
        return ledger.routes()

    # ----------------------------------------------------------- vision
    @app.post("/api/visibility/check")
    async def visibility(flash: list[UploadFile] = File(...), noflash: UploadFile | None = File(None),
                         vehicle_class: str = Form("heavy"), engine_running: bool = Form(True),
                         plate_box: str = Form(""), vehicle_box: str = Form(""),
                         lat: float | None = Form(None), lon: float | None = Form(None), save: bool = Form(True)):
        from .vision import check_vehicle
        flashes = [await read(f) for f in flash]
        try:
            nf = await read(noflash)
            r = await run_in_threadpool(check_vehicle, [f for f in flashes if f], nf, vehicle_class, engine_running,
                                        box(plate_box), box(vehicle_box))
        except ValueError as e:
            raise HTTPException(400, str(e))
        return await run_in_threadpool(services.record_visibility, ledger, r, lat if save else None, lon if save else None)

    @app.post("/api/visibility/card")
    async def card(flash: UploadFile = File(...), noflash: UploadFile | None = File(None),
                   ref_box: str = Form(""), test_box: str = Form(""), card_side: str = Form("left")):
        from .vision import check_tape
        try:
            fl, nf = await read(flash), await read(noflash)
            return await run_in_threadpool(check_tape, fl, nf, box(ref_box), box(test_box), card_side)
        except ValueError as e:
            raise HTTPException(400, str(e))

    # ----------------------------------------------------------- patrol
    @app.post("/api/patrol/analyse")
    async def patrol(video: UploadFile = File(...), gps: UploadFile | None = File(None),
                     ego_kmh: float = Form(60.0), hfov_deg: float = Form(100.0), user: dict = Depends(officer)):
        from .patrol import analyse_video
        data = await read(video)
        gps_d = None
        if gps is not None:
            g = load_drive_gps((await read(gps)).decode("utf-8", "replace"))
            gps_d = g
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / ("clip" + Path(video.filename or "a.mp4").suffix)
            p.write_bytes(data)
            try:
                # CPU-heavy (about a minute on a small server): keep it off the event loop
                # so other requests and the host's health check still get answers.
                r = await run_in_threadpool(analyse_video, p, ego_kmh=ego_kmh, gps=gps_d, hfov_deg=hfov_deg)
            except ValueError as e:
                raise HTTPException(400, str(e))
        return await run_in_threadpool(services.record_patrol, ledger, r)

    def load_drive_gps(text):
        from .vibration.ingest import _read
        import numpy as np
        g = _read(text)
        if "t" not in g or "lat" not in g:
            raise HTTPException(400, "GPS file needs t, lat, lon (and speed) columns")
        out = {"t": g["t"] - g["t"][0], "lat": g["lat"], "lon": g["lon"]}
        if "speed" in g:
            out["speed"] = g["speed"]
        return out

    # -------------------------------------------------------- vibration
    @app.post("/api/vibration/ingest")
    async def vibration(motion: UploadFile = File(...), gps: UploadFile | None = File(None), night: bool = Form(True)):
        text = (await read(motion)).decode("utf-8", "replace")
        gtext = (await read(gps)).decode("utf-8", "replace") if gps is not None else None
        try:
            drive = await run_in_threadpool(load_drive, text, gtext)
        except ValueError as e:
            raise HTTPException(400, str(e))
        if "lat" not in drive:
            raise HTTPException(400, "motion log has no GPS; add lat/lon columns or a GPS file")
        return await run_in_threadpool(services.record_vibration, ledger, drive, night=night)

    # ----------------------------------------------------------- reports
    @app.post("/api/reports")
    async def report(photo: UploadFile = File(...), meta: str = Form(...)):
        img = await read(photo)
        m = json.loads(meta)
        res = check_report(img, m, ledger)
        if not res["accepted"]:
            return JSONResponse({"accepted": False, "checks": res["checks"]}, status_code=422)
        media = services.save_media(img)
        kind = m.get("kind") if m.get("kind") in KIND_TITLES else "other"
        hid, merged = ledger.report(kind, float(m["lat"]), float(m["lon"]), "citizen", media=media,
                                    checks=res["checks"], reporter_id=res["reporter_id"], phash=res["phash"],
                                    attrs={"note": (m.get("note") or "")[:500], "trust": res["weight"]})
        return {"accepted": True, "hazard_id": hid, "merged": merged, "checks": res["checks"],
                "trust": res["trust"], "media": media}

    @app.get("/api/reports/mine")
    def mine(reporter: str):
        rows = ledger.conn.execute(
            "SELECT DISTINCT hazard_id FROM evidence WHERE reporter_id=? ORDER BY ts DESC LIMIT 50", (reporter,)).fetchall()
        return [ledger.hazard(r[0]) for r in rows if ledger.hazard(r[0])]

    # ----------------------------------------------------------- ledger
    @app.get("/api/hazards")
    def hazards(status: str | None = None, kind: str | None = None, route: str | None = None, active: bool = False):
        return ledger.hazards(status=status, kind=kind, route_id=route, active_only=active, limit=2000)

    @app.get("/api/hazards/{hid}")
    def hazard(hid: int):
        h = ledger.hazard(hid)
        if not h:
            raise HTTPException(404)
        h["draft"] = draft_notice(h, copilot.rules)
        return h

    @app.post("/api/hazards/{hid}/status")
    def set_status(hid: int, status: str = Form(...), note: str = Form(""), user: dict = Depends(officer)):
        own_hazard(hid, user)
        try:
            return ledger.set_status(hid, status, user["name"], note)
        except PermissionError as e:
            raise HTTPException(403, str(e))
        except (ValueError, KeyError) as e:
            raise HTTPException(400, str(e))

    @app.post("/api/hazards/{hid}/verify")
    async def verify(hid: int, method: str = Form(...), flash: UploadFile | None = File(None),
                     noflash: UploadFile | None = File(None), motion: UploadFile | None = File(None),
                     photo: UploadFile | None = File(None), dark_found: bool = Form(True), marked: bool = Form(False),
                     user: dict = Depends(officer)):
        h = own_hazard(hid, user)
        media, measurement, fixed = None, {"method": method}, False
        if method == "flash_check" and flash is not None:
            from .vision import check_vehicle
            cls = "heavy"
            fl, nf = await read(flash), await read(noflash)
            r = await run_in_threadpool(check_vehicle, fl, nf, cls)
            media = services.save_media(r.pop("_annotated"))
            measurement.update({"verdict": r["verdict"], "score": r["score"], "reasons": r["reasons"]})
            fixed = r["verdict"] == "PASS"
        elif method == "patrol_pass":
            measurement["dark_vehicle_found"] = dark_found
            fixed = not dark_found
        elif method == "vibration" and motion is not None:
            from .vibration import analyse
            drive = load_drive((await read(motion)).decode("utf-8", "replace"))
            res = await run_in_threadpool(analyse, drive)
            near_ev = [e for e in res["events"] if e.get("lat") and geo.haversine(e["lat"], e["lon"], h["lat"], h["lon"]) < 30]
            near_seg = [s for s in res["segments"] if geo.haversine(s["lat"], s["lon"], h["lat"], h["lon"]) < 80]
            passed = bool(near_seg) or any(geo.haversine(float(a), float(b), h["lat"], h["lon"]) < 30
                                           for a, b in zip(drive["lat"], drive["lon"]))
            measurement.update({"events_near": near_ev, "segments_near": near_seg, "passed_location": passed})
            fixed = passed and not near_ev and all(s["class"] == "smooth" for s in near_seg)
            if not passed:
                raise HTTPException(400, "this drive did not pass the hazard")
        elif method == "marking_photo" and photo is not None:
            media = services.save_media(await read(photo))
            measurement["marked"] = marked
            fixed = bool(marked) and h["kind"] == "hump"
        else:
            raise HTTPException(400, "unknown method or missing file")
        return ledger.verify_fix(hid, method, measurement, fixed, media=media)

    # -------------------------------------------------------- safe speed
    @app.get("/api/stretches")
    def get_stretches(route: str, vehicle: str = "car", night: bool = True, wet: bool = False, glare: bool = False):
        try:
            return services.stretches(ledger, route, vehicle, night, wet, glare)
        except KeyError:
            raise HTTPException(404, "route not found")

    @app.get("/api/network")
    def get_network(vehicle: str = "car", night: bool = True, wet: bool = False, glare: bool = False):
        if vehicle not in LEGAL:
            raise HTTPException(400, "unknown vehicle")
        return services.network(ledger, vehicle, night, wet, glare)

    @app.get("/api/advice")
    def get_advice(lat: float, lon: float, vehicle: str = "car", heading: float | None = None, night: bool = True):
        if vehicle not in LEGAL:
            raise HTTPException(400, "unknown vehicle")
        return services.advice(ledger, lat, lon, vehicle, heading, night)

    @app.get("/api/proof")
    def get_proof(route: str | None = None):
        return services.proof(ledger, route)

    # ----------------------------------------------------------- copilot
    @app.post("/api/copilot")
    def ask(question: str = Form(...), lang: str = Form("English"), engine: str = Form("auto")):
        return copilot.ask(question[:2000], lang, engine)

    # ------------------------------------------------------------- web
    config.MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    app.mount("/media", StaticFiles(directory=str(config.MEDIA_DIR)), name="media")
    (config.DATA / "synthetic").mkdir(parents=True, exist_ok=True)
    app.mount("/samples", StaticFiles(directory=str(config.DATA / "synthetic")), name="samples")
    app.mount("/demo-assets", StaticFiles(directory=str(config.DATA / "demo")), name="demo-assets")
    for part in ("story", "command", "drive", "report", "shared"):
        app.mount(f"/{part}", StaticFiles(directory=str(config.WEB / part), html=True), name=part)

    @app.get("/")
    def root():
        return RedirectResponse("/story/")

    return app
