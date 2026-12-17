"""Record the real Command app as a demo video (data/demo/nightproof_app_demo.mp4).

It opens Command in a headless browser, shows the welcome screen with the demo accounts, plays the
guided demo, then sends one signed phone report so the live update lands on camera.

    pip install playwright imageio-ffmpeg      (uses Microsoft Edge if installed, else `playwright install chromium`)
    python app.py                               (server running, demo data seeded)
    python scripts/record_app_demo.py [http://localhost:8000]

The phone report is added to the ledger of the server you record against: use a local server.
"""
import asyncio
import base64
import json
import subprocess
import sys
import tempfile
import urllib.request
import uuid
from pathlib import Path

import imageio_ffmpeg
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
OUT = ROOT / "data" / "demo" / "nightproof_app_demo.mp4"
POSTER = ROOT / "data" / "demo" / "app_demo_poster.jpg"
W, H = 1280, 800

CARD = """(([kicker, title, sub, ms]) => new Promise((done) => {
  const d = document.createElement('div');
  d.style.cssText = 'position:fixed;inset:0;z-index:99999;display:grid;place-content:center;text-align:center;gap:14px;' +
    'background:radial-gradient(900px 500px at 50% 40%,#16202c,#05080c);color:#e6edf3;font-family:Inter,system-ui,sans-serif;' +
    'opacity:0;transition:opacity .6s';
  d.innerHTML = `<div style="color:#fbbc04;font-size:14px;letter-spacing:.22em;text-transform:uppercase;font-weight:700">${kicker}</div>
    <div style="font-size:54px;font-weight:800;letter-spacing:-.02em;line-height:1.05">${title}</div>
    <div style="font-size:19px;color:#9aa7b6">${sub}</div>`;
  document.body.append(d);
  requestAnimationFrame(() => (d.style.opacity = 1));
  setTimeout(() => { d.style.opacity = 0; setTimeout(() => { d.remove(); done(); }, 650); }, ms);
}))"""


def send_report(lat, lon):
    """One signed photo report, exactly as the Report app would send it."""
    from cryptography.hazmat.primitives.asymmetric import ec
    from nightproof.demo import _photo, _signed_meta
    img = _photo("pothole", 7)
    meta = _signed_meta(img, lat, lon, "pothole", ec.generate_private_key(ec.SECP256R1()))
    b = uuid.uuid4().hex
    body = (f"--{b}\r\nContent-Disposition: form-data; name=\"meta\"\r\n\r\n{json.dumps(meta)}\r\n"
            f"--{b}\r\nContent-Disposition: form-data; name=\"photo\"; filename=\"p.jpg\"\r\n"
            f"Content-Type: image/jpeg\r\n\r\n").encode() + img + f"\r\n--{b}--\r\n".encode()
    req = urllib.request.Request(BASE + "/api/reports", data=body, headers={"Content-Type": f"multipart/form-data; boundary={b}"})
    return json.loads(urllib.request.urlopen(req).read())


async def main():
    tmp = Path(tempfile.mkdtemp(prefix="np_rec_"))
    frames = []
    async with async_playwright() as p:
        try:
            browser = await p.chromium.launch(channel="msedge", headless=True, args=["--ignore-gpu-blocklist", "--enable-gpu-rasterization"])
        except Exception:
            browser = await p.chromium.launch(headless=True)
        ctx = await browser.new_context(viewport={"width": W, "height": H}, device_scale_factor=1)
        page = await ctx.new_page()
        await page.goto(BASE + "/command/")
        await page.evaluate("localStorage.clear()")
        await page.goto(BASE + "/command/")
        await page.wait_for_selector(".wl-acct em b", timeout=180_000)  # counts are in
        await page.wait_for_timeout(2500)                               # tiles settle

        cdp = await ctx.new_cdp_session(page)

        async def on_frame(ev):
            f = tmp / f"{len(frames):05d}.jpg"
            f.write_bytes(base64.b64decode(ev["data"]))
            frames.append((ev["metadata"]["timestamp"], f))
            try:
                await cdp.send("Page.screencastFrameAck", {"sessionId": ev["sessionId"]})
            except Exception:
                pass

        cdp.on("Page.screencastFrame", lambda ev: asyncio.ensure_future(on_frame(ev)))
        await cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 90, "maxWidth": W, "maxHeight": H})

        await page.evaluate(CARD, ["Road Safety Hackathon 2027 · Team CATALYX", "NightProof Command",
                                   "The real app, live on Tamil Nadu highways (demo data)", 3200])
        await page.wait_for_timeout(4500)                    # the welcome screen with the demo accounts
        await page.evaluate("document.querySelector('#wl-tour').click()")
        await page.wait_for_selector("#tr-final:not([hidden])", timeout=240_000)
        await page.wait_for_timeout(3500)
        await page.evaluate("document.querySelector('#tr-explore').click()")
        await page.wait_for_timeout(1600)

        # A phone report arrives while we watch.
        await page.evaluate("npMap.flyTo({ center: [79.15, 12.93], zoom: 10.2, duration: 2200 })")
        await page.wait_for_timeout(2600)
        await page.evaluate(CARD.replace("inset:0", "left:50%;top:40px;transform:translateX(-50%);padding:14px 26px;border-radius:16px")
                            .replace("font-size:54px", "font-size:24px").replace("gap:14px", "gap:4px"),
                            ["Live", "A driver reports a pothole from a phone", "Signed on the phone, checked, routed: watch it land", 2600])
        send_report(12.9165, 79.1325)
        await page.wait_for_selector(".live-card", timeout=30_000)
        await page.wait_for_timeout(4500)
        await page.evaluate("document.querySelector('.live-card button').click()")
        await page.wait_for_timeout(5000)
        await page.evaluate(f"({CARD})(['Find it · fix it · prove it', 'NightProof', 'nightproof.onrender.com', 60000]) && 0")
        await page.wait_for_timeout(3500)                    # end on the title card
        await cdp.send("Page.stopScreencast")
        await page.wait_for_timeout(300)
        await browser.close()

    if len(frames) < 20:
        sys.exit("too few frames captured")
    frames.sort()
    lines = []
    for (t, f), (t2, _) in zip(frames, frames[1:] + [(frames[-1][0] + 0.5, None)]):
        lines += [f"file '{f.as_posix()}'", f"duration {max(0.001, t2 - t):.4f}"]
    lines.append(f"file '{frames[-1][1].as_posix()}'")
    (tmp / "list.txt").write_text("\n".join(lines))
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    subprocess.run([ff, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(tmp / "list.txt"),
                    "-vf", f"fps=30,scale={W}:{H}:flags=lanczos,format=yuv420p", "-c:v", "libx264", "-preset", "slow",
                    "-crf", "23", "-movflags", "+faststart", str(OUT)], check=True)
    subprocess.run([ff, "-y", "-loglevel", "error", "-ss", "40", "-i", str(OUT), "-frames:v", "1", "-q:v", "3", str(POSTER)], check=True)
    secs = frames[-1][0] - frames[0][0]
    print(f"wrote {OUT} ({len(frames)} frames, {secs:.1f} s, {OUT.stat().st_size / 1e6:.1f} MB) and {POSTER.name}")


if __name__ == "__main__":
    asyncio.run(main())
