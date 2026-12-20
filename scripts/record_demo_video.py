"""Record and edit the submission demo video (under 2 minutes), from the real running app.

Every scene is the app itself, driven in a headless browser: the story simulator, the Drive self-check, the
patrol analysis, Command, the Drive night warning, a report sent from the Report app, and a verified fix.
Scenes are recorded in real time, then cut to length, captioned and set to a soundtrack generated here.

    pip install playwright imageio-ffmpeg     (uses Microsoft Edge if installed, else `playwright install chromium`)
    python app.py                              (server running, demo data seeded; use a local server)
    python scripts/record_demo_video.py [out.mp4] [--only name,name] [--edit-only]

Recorded scenes are kept in .video_cache/ so the edit can be re-run without recording again.
"""
import asyncio
import base64
import json
import subprocess
import sys
import wave
from pathlib import Path

import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
BASE = "http://localhost:8000"
CACHE = ROOT / ".video_cache"
SYN = ROOT / "data" / "synthetic"
args = [a for a in sys.argv[1:] if not a.startswith("--") and not a.endswith(",")]
ONLY = sys.argv[sys.argv.index("--only") + 1].split(",") if "--only" in sys.argv else None
if ONLY:
    args = [a for a in args if a != sys.argv[sys.argv.index("--only") + 1]]
OUT = Path(args[0]).resolve() if args else ROOT / "data" / "demo" / "nightproof_app_demo.mp4"
W, H, FPS, BAND = 1920, 1080, 30, 132          # picture, frame rate, caption band height
DESK, PHONE = (1440, 711, 1.33334), (400, 830, 2)          # page width, height, pixel ratio


# ------------------------------------------------------------------ recording
class Rec:
    """Screencast of one page: real-time frames, plus named marks for the edit."""

    def __init__(self, page, name):
        self.page, self.dir, self.frames, self.marks = page, CACHE / name, [], {}

    async def start(self):
        self.dir.mkdir(parents=True, exist_ok=True)
        for f in self.dir.glob("*.jpg"):
            f.unlink()
        self.cdp = await self.page.context.new_cdp_session(self.page)
        self.cdp.on("Page.screencastFrame", lambda ev: asyncio.ensure_future(self._on(ev)))
        await self.cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 92})

    async def _on(self, ev):
        f = self.dir / f"{len(self.frames):05d}.jpg"
        self.frames.append((ev["metadata"]["timestamp"], f.name))
        f.write_bytes(base64.b64decode(ev["data"]))
        try:
            await self.cdp.send("Page.screencastFrameAck", {"sessionId": ev["sessionId"]})
        except Exception:
            pass

    async def mark(self, name):
        await self.page.evaluate("document.body.style.outline = document.body.style.outline ? '' : '0px solid'")
        self.marks[name] = await self.page.evaluate("Date.now()/1000")

    async def stop(self):
        await self.cdp.send("Page.stopScreencast")
        await asyncio.sleep(0.3)
        self.frames.sort()
        (self.dir / "index.json").write_text(json.dumps({"frames": self.frames, "marks": self.marks}))
        print(f"  {self.dir.name}: {len(self.frames)} frames, {self.frames[-1][0] - self.frames[0][0]:.1f} s")


async def new_page(b, size, url=None, **ctx):
    """A page of exactly this size, drawn at the browser's own pixel ratio so the screencast stays sharp."""
    page = await (await b[size].new_context(no_viewport=True, **ctx)).new_page()
    cdp = await page.context.new_cdp_session(page)
    await cdp.send("Emulation.setDeviceMetricsOverride", {"width": size[0], "height": size[1], "deviceScaleFactor": 0, "mobile": False})
    page.np_cdp = cdp
    if url:
        await page.goto(BASE + url)
    return page


async def until(page, js, timeout=60):
    for _ in range(int(timeout / 0.15)):
        if await page.evaluate(js):
            return
        await asyncio.sleep(0.15)
    raise TimeoutError(js)


async def click(page, sel):
    await page.evaluate(f"document.querySelector({json.dumps(sel)}).click()")


async def story(b):
    page = await new_page(b, DESK, "/")
    await page.wait_for_timeout(1500)
    await page.add_style_tag(content=".scroll-cue,.hero-btns .btn,nav,header{visibility:hidden}")
    r = Rec(page, "hero"); await r.start()
    await page.evaluate("window.__np.hero.z = 300")
    await page.wait_for_timeout(5200)
    await r.mark("none")
    await page.evaluate("document.querySelector('#heroTape [data-q=\"0\"]').click(); window.__np.hero.z = 170; window.__np.hero.fade = 0")
    await page.wait_for_timeout(7000)
    await r.stop()

    await page.evaluate("document.querySelector('.presets [data-q=\"0\"]').click()")
    await page.evaluate("document.querySelector('#sim .sim-grid').scrollIntoView({block:'center'})")
    await page.wait_for_timeout(1800)
    r = Rec(page, "sim"); await r.start()
    await page.wait_for_timeout(1500)
    await r.mark("go"); await click(page, "#drive")
    await page.wait_for_timeout(10500)
    await r.stop()


async def check(b):
    page = await new_page(b, PHONE, "/drive/")
    await page.wait_for_timeout(2500)
    await page.evaluate("[...document.querySelectorAll('button,a')].find(e => /check my tape/i.test(e.textContent))?.click()")
    await page.evaluate("document.querySelectorAll('details').forEach(d => d.open = true)")
    await page.wait_for_timeout(800)
    r = Rec(page, "check"); await r.start()
    for kind in ("genuine", "fake"):
        await page.set_input_files("#f1", str(SYN / f"rear_{kind}_flash.jpg"))
        await page.set_input_files("#f2", str(SYN / f"rear_{kind}_noflash.jpg"))
        await page.evaluate("document.querySelector('#res').innerHTML = ''")
        await page.wait_for_timeout(600)
        await r.mark(kind + "_go"); await click(page, "#up")
        await until(page, "/PASS|FAIL/i.test(document.querySelector('#res').textContent) && document.querySelector('#res img')", 60)
        await r.mark(kind)
        await page.evaluate("document.querySelector('#res').scrollIntoView({behavior:'smooth',block:'start'})")
        await page.wait_for_timeout(6500)
    await r.stop()


async def command_page(b, office="state", scene=None):
    """Command, signed in as one of the demo offices. With a scene name, the sign-in itself is recorded."""
    page = await new_page(b, DESK, "/command/")
    await page.evaluate("localStorage.np_guide = '1'")
    await page.goto(BASE + "/command/")
    await page.wait_for_selector(".wl-acct em b", timeout=180_000)
    await page.wait_for_timeout(1500)
    if scene:
        r = Rec(page, scene); await r.start(); await page.wait_for_timeout(1000)
    await click(page, f'.wl-acct[data-id="{office}"]')
    await page.wait_for_timeout(1200)
    await click(page, "#si-go")
    await page.wait_for_timeout(3500)
    if scene:
        await r.stop()
    return page


DARK = "fetch('/api/hazards').then(r=>r.json()).then(a=>a.filter(h=>h.kind==='dark_vehicle'&&h.status!=='closed').sort((x,y)=>y.priority-x.priority)[0].id)"


async def command(b):
    page = await command_page(b, scene="signin")
    r = Rec(page, "state"); await r.start()
    await page.wait_for_timeout(3500)
    hid = await page.evaluate(DARK)
    await r.mark("pick")
    await click(page, f'.item[data-id="{hid}"]')
    await page.wait_for_timeout(5500)
    await r.mark("stretch")
    await page.evaluate("document.querySelector('[data-tab=stretch]').click()")
    await page.wait_for_timeout(1200)
    await page.evaluate("document.querySelector('#pane .item').click()")
    await page.wait_for_timeout(7000)
    await r.stop()

    r = Rec(page, "fix"); await page.evaluate("document.querySelector('[data-tab=queue]').click()")
    await page.wait_for_timeout(900)
    await click(page, f'.item[data-id="{hid}"]')
    await page.wait_for_timeout(3500)
    await page.evaluate("document.querySelector('#vdark').checked = true")
    await r.start(); await page.wait_for_timeout(1200)
    await r.mark("fail"); await click(page, "#verify")
    await page.wait_for_timeout(3500)
    await page.evaluate("document.querySelector('#vdark').checked = false")
    await r.mark("pass"); await click(page, "#verify")
    await page.wait_for_timeout(5000)
    await r.stop()

    await page.evaluate("document.querySelector('[data-tab=proof]').click()")
    await page.wait_for_timeout(1500)
    r = Rec(page, "proof"); await r.start()
    await page.wait_for_timeout(6000); await r.stop()


async def patrol(b):
    page = await command_page(b, "patrol")
    await page.evaluate("document.querySelector('[data-tab=analyse]').click()")
    await page.wait_for_timeout(800)
    await page.evaluate("document.querySelector('#go2').scrollIntoView({block:'center'})")
    await page.wait_for_timeout(500)
    r = Rec(page, "patrol"); await r.start()
    await page.wait_for_timeout(800)
    await r.mark("go"); await click(page, "#smp3")
    await until(page, "/tracked/.test(document.querySelector('#r2').textContent)", 240)
    await r.mark("done")
    await page.evaluate("document.querySelector('#r2').scrollIntoView({behavior:'smooth',block:'center'})")
    await page.wait_for_timeout(4500)
    await r.mark("open"); await page.evaluate("[...document.querySelectorAll('#r2 [data-h]')].pop().click()")
    await page.wait_for_timeout(2500)
    await page.evaluate("document.querySelector('#pane img.evidence')?.scrollIntoView({behavior:'smooth',block:'center'})")
    await page.wait_for_timeout(4500)
    await r.stop()


async def drive(b):
    page = await new_page(b, PHONE, "/drive/")
    await page.wait_for_timeout(5000)
    r = Rec(page, "drive"); await r.start()
    await r.mark("go"); await click(page, "#sim")
    for _ in range(12):
        await asyncio.sleep(1.5)
        print("  ", len(r.frames), (await page.inner_text("#banner")).replace("\n", " ")[:70], flush=True)
    await r.stop()


async def report(b):
    """The phone and Command at the same time: the report is sent by the real Report app."""
    cmd = await command_page(b)
    await cmd.evaluate("npMap.jumpTo({ center: [79.1325, 12.95], zoom: 10.6 })")
    ph = await new_page(b, PHONE, "/report/", permissions=["camera", "geolocation"],
                        geolocation={"latitude": 12.9165, "longitude": 79.1325, "accuracy": 8})
    await ph.wait_for_timeout(3500)
    rp, rc = Rec(ph, "report_phone"), Rec(cmd, "report_cmd")
    await rp.start(); await rc.start()
    await rp.mark("go")
    await ph.evaluate("[...document.querySelectorAll('#kinds button')].find(b => /pothole/i.test(b.dataset.k + b.textContent)).click()")
    await ph.wait_for_timeout(900)
    await click(ph, "#open"); await ph.wait_for_timeout(1800)
    await rp.mark("shot"); await click(ph, "#take"); await ph.wait_for_timeout(2200)
    await ph.evaluate("document.querySelector('#send').scrollIntoView({behavior:'smooth',block:'center'})")
    await ph.wait_for_timeout(900)
    await rp.mark("send"); await click(ph, "#send")
    await until(ph, "/Received|Not accepted/.test(document.querySelector('#out').textContent)", 30)
    print("  report:", (await ph.inner_text("#out"))[:160].replace("\n", " "))
    await ph.evaluate("document.querySelector('#out').scrollIntoView({behavior:'smooth',block:'center'})")
    await cmd.wait_for_selector(".live-card", timeout=30_000)
    await rc.mark("land")
    await cmd.wait_for_timeout(2500)
    await click(cmd, ".live-card button")
    await cmd.wait_for_timeout(4500)
    await rp.stop(); await rc.stop()


async def extra(b):
    """Humps and potholes from a phone's motion log, then a question in the Ask tab."""
    page = await command_page(b)
    await page.evaluate("document.querySelector('[data-tab=analyse]').click()")
    await page.wait_for_timeout(800)
    await page.evaluate("document.querySelector('#go3').scrollIntoView({block:'center'})")
    await page.wait_for_timeout(600)
    r = Rec(page, "extra"); await r.start()
    await page.wait_for_timeout(700)
    await r.mark("go"); await click(page, "#smp4")
    await until(page, "/event/.test(document.querySelector('#r3').textContent)", 60)
    await r.mark("done")
    await page.evaluate("document.querySelector('#r3').scrollIntoView({behavior:'smooth',block:'center'})")
    await page.wait_for_timeout(3500)
    await page.evaluate("document.querySelector('[data-tab=copilot]').click()"); await page.wait_for_timeout(700)
    await r.mark("ask"); await page.evaluate("[...document.querySelectorAll('.sug')].pop().click()")
    await until(page, "document.querySelectorAll('#chat .msg.a:not(.typing)').length > 0", 30)
    await r.mark("answer"); await page.wait_for_timeout(4500)
    await r.stop()


async def record():
    from nightproof.demo import _photo
    from playwright.async_api import async_playwright
    CACHE.mkdir(exist_ok=True)
    (CACHE / "cam.jpg").write_bytes(_photo("pothole", 23))
    cam = CACHE / "cam.mjpeg"
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-loop", "1", "-i", str(CACHE / "cam.jpg"), "-t", "2", "-r", "15",
                    "-vf", "scale=1280:960", "-q:v", "2", str(cam)], check=True)
    flags = ["--ignore-gpu-blocklist", "--enable-gpu-rasterization", "--use-fake-ui-for-media-stream",
             "--use-fake-device-for-media-stream", f"--use-file-for-fake-video-capture={cam}"]
    async with async_playwright() as p:
        b = {}
        for size in (DESK, PHONE):
            a = flags + [f"--force-device-scale-factor={size[2]}"]
            try:
                b[size] = await p.chromium.launch(channel="msedge", headless=True, args=a)
            except Exception:
                b[size] = await p.chromium.launch(headless=True, args=a)
        for name, fn in dict(story=story, check=check, patrol=patrol, command=command, drive=drive, report=report, extra=extra).items():
            if ONLY is None or name in ONLY:
                print(name)
                await fn(b)
                for x in b.values():            # free the maps before the next scene
                    for c in x.contexts:
                        await c.close()
        for x in b.values():
            await x.close()


if __name__ == "__main__":
    if "--edit-only" not in sys.argv:
        asyncio.run(record())
    from video_edit import edit
    edit(CACHE, OUT, W, H, FPS, BAND)
