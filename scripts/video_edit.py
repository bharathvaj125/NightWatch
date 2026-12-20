"""Edit the recorded scenes into the demo video: cuts, captions, phone frames and a generated soundtrack.

Called by record_demo_video.py. The timeline below is the script of the video:
20 s problem, 70 s solution working, 28 s impact and what is next.
"""
import json
import subprocess
import wave
from functools import lru_cache

import cv2
import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

BG, CARD, TEXT, MUTED = (8, 12, 18), (19, 27, 38), (242, 245, 248), (160, 174, 190)
AMBER, RED, GREEN = (255, 176, 32), (255, 90, 79), (61, 220, 132)


@lru_cache(None)
def font(size, bold=False):
    for f in (("segoeuib.ttf" if bold else "segoeui.ttf"), ("arialbd.ttf" if bold else "arial.ttf"), ("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf")):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            pass
    return ImageFont.load_default(size)


class Scene:
    """One recorded scene; at(t) gives the frame shown t seconds after its first frame."""

    def __init__(self, cache, name):
        self.dir = cache / name
        j = json.loads((self.dir / "index.json").read_text())
        self.ts = np.array([f[0] for f in j["frames"]])
        self.files = [f[1] for f in j["frames"]]
        self.t0 = self.ts[0]
        self.marks = {k: v - self.t0 for k, v in j["marks"].items()}
        self.last = (None, None)

    def at(self, t):
        i = max(0, int(np.searchsorted(self.ts, self.t0 + t, side="right")) - 1)
        if self.last[0] != i:
            self.last = (i, Image.open(self.dir / self.files[i]).convert("RGB"))
        return self.last[1]


def wrap(d, text, f, width):
    lines, cur = [], ""
    for word in text.split():
        if d.textlength((cur + " " + word).strip(), font=f) > width and cur:
            lines.append(cur); cur = word
        else:
            cur = (cur + " " + word).strip()
    return lines + [cur]


def rich(d, xy, text, size, width, color=TEXT, bold=True, gap=1.22):
    """Wrapped text; returns the y below it."""
    f, (x, y) = font(size, bold), xy
    for line in wrap(d, text, f, width):
        d.text((x, y), line, font=f, fill=color)
        y += int(size * gap)
    return y


def rounded(im, r):
    m = Image.new("L", im.size, 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, im.width - 1, im.height - 1], r, fill=255)
    return m


def soundtrack(path, secs, hits, sr=44100):
    """An original ambient pad: four slow chords, a soft pulse, and a low hit at chosen moments."""
    n = int(secs * sr); t = np.arange(n) / sr
    out = np.zeros(n)
    chords = [(110, 164.81, 220, 261.63), (87.31, 130.81, 220, 261.63), (130.81, 196, 261.63, 329.63), (98, 146.83, 246.94, 293.66)]
    bar = 7.4
    for k in range(int(secs / bar) + 2):
        a, b = int(k * bar * sr), int((k * bar + bar + 2.5) * sr)
        b = min(b, n)
        if a >= n:
            break
        u = t[a:b] - t[a]
        env = np.clip(u / 2.2, 0, 1) * np.clip((bar + 2.5 - u) / 2.5, 0, 1)
        for i, f in enumerate(chords[k % 4]):
            for det in (-0.35, 0.35):
                ph = 2 * np.pi * (f + det) * u
                out[a:b] += env * (np.sin(ph) + 0.28 * np.sin(2 * ph) + 0.10 * np.sin(3 * ph)) * (0.055 if i else 0.085)
    for k in range(int(20 / 0.8), int(secs / 0.8)):                 # pulse starts with the solution
        a = int(k * 0.8 * sr); u = np.arange(int(0.5 * sr)) / sr
        f = chords[int(k * 0.8 / bar) % 4][(0, 2, 3, 2)[k % 4]] * 2
        s = np.sin(2 * np.pi * f * u) * np.exp(-u * 9) * 0.045
        e = min(n, a + len(s)); out[a:e] += s[:e - a]
    for h in hits:
        a = int(h * sr); u = np.arange(int(2.2 * sr)) / sr
        s = np.sin(2 * np.pi * (38 * u + 14 * (1 - np.exp(-u * 9)))) * np.exp(-u * 2.6) * 0.5
        e = min(n, a + len(s)); out[a:e] += s[:e - a]
    out *= np.clip(t / 1.5, 0, 1) * np.clip((secs - t) / 2.5, 0, 1)
    d = int(0.23 * sr); wet = out.copy(); wet[d:] += 0.3 * out[:-d]
    r = np.roll(wet, int(0.011 * sr))
    st = np.stack([wet, r], 1); st = st / np.abs(st).max() * 0.6
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(sr); w.writeframes((st * 32767).astype("<i2").tobytes())


def edit(cache, out, W, H, FPS, BAND):
    S = {n: Scene(cache, n) for n in ("hero", "sim", "check", "patrol", "signin", "state", "fix", "proof", "drive", "report_phone", "report_cmd", "extra")}
    M = {n: s.marks for n, s in S.items()}
    top = H - BAND
    root = cache.parent
    clip = cv2.VideoCapture(str(root / "data/demo/patrol_demo_web.mp4"))
    clip_fps = clip.get(cv2.CAP_PROP_FPS) or 25
    clip_frames = []
    while True:
        ok, f = clip.read()
        if not ok:
            break
        fh, fw = f.shape[:2]
        f = cv2.resize(f[int(.24 * fh):int(.74 * fh), int(.08 * fw):int(.58 * fw)], (960, 540), interpolation=cv2.INTER_CUBIC)
        clip_frames.append((255 * (f / 255.0) ** 0.6).astype(np.uint8)[:, :, ::-1])     # cropped and brightened to be seen

    def full(name, t0, crop=None):
        """Desktop scene across the whole picture."""
        memo = [None, None]
        def f(t, dur):
            src = im = S[name].at(t0 + t)
            if memo[0] is src:
                return memo[1].copy()
            if crop:
                im = im.crop(tuple(int(v * s) for v, s in zip(crop, (im.width, im.height) * 2)))
            c = Image.new("RGB", (W, top), BG); r = max(W / im.width, top / im.height)
            im = im.resize((round(im.width * r), round(im.height * r)), Image.LANCZOS)
            c.paste(im, ((W - im.width) // 2, 0)); memo[:] = [src, c]; return c.copy()
        return f

    real = []
    for n in ("trailer_rural_road", "flatbed_indore", "nh48_dusk"):              # real photos; credits in data/real/CREDITS.md
        im = Image.open(root / f"data/real/{n}.jpg").convert("RGB"); r = 1.12 * max(W / im.width, top / im.height)
        real.append(im.resize((round(im.width * r), round(im.height * r)), Image.LANCZOS))

    def photos(t, dur):
        """Real road photos, slowly moving, one dissolving into the next."""
        each = dur / len(real); i = min(len(real) - 1, int(t / each))
        def one(j):
            im, k = real[j], min(1, max(0, (t - j * each + 0.4) / (each + 0.4)))
            x, y = (im.width - W) * k, (im.height - top) * (0.75 if j < 2 else 0.9)
            return im.transform((W, top), Image.AFFINE, (1, 0, x, 0, 1, y), Image.BILINEAR)
        c, left = one(i), (i + 1) * each - t
        return Image.blend(c, one(i + 1), 1 - left / 0.4) if i + 1 < len(real) and left < 0.4 else c

    def extra(t, dur):
        g, ask = M["extra"], t >= 3.0
        s = g["ask"] - 0.3 + (t - 3.0) if ask else g["go"] - 0.3 + t if t < 0.9 else g["done"] + 0.9 + (t - 0.9)
        im = S["extra"].at(s); im = im.crop((int(im.width * .681), int(im.height * .035), im.width, im.height)); h = 850
        im = im.resize((round(im.width * h / im.height), h), Image.LANCZOS)
        c = Image.new("RGB", (W, top), BG); c.paste(im, (W - im.width - 110, (top - h) // 2), rounded(im, 22)); d = ImageDraw.Draw(c)
        y = rich(d, (130, 230), "Ask in plain words" if ask else "A phone in a bus finds humps and potholes", 64, 960)
        rich(d, (130, y + 26), "Every answer names its source, from the hazard list or the road rules." if ask
             else "From its motion sensor, on an ordinary trip. Each one lowers the safe speed on that stretch.", 40, 940, MUTED, False)
        return c

    phones = {}

    def phone_on(c, im, x, h=890):
        if phones.get("src") is not im:
            small = im.resize((round(im.width * h / im.height), h), Image.LANCZOS); phones.update(src=im, im=small, mask=rounded(small, 36))
        im, y = phones["im"], (top - h) // 2
        ImageDraw.Draw(c).rounded_rectangle([x - 11, y - 11, x + im.width + 10, y + h + 10], 46, fill=(34, 44, 58))
        c.paste(im, (x, y), phones["mask"])

    def phone(name, steps, side):
        """Phone scene with words beside it. steps = [(from_output_s, scene_s)], side(d, c, t) draws the right part."""
        def f(t, dur):
            c = Image.new("RGB", (W, top), BG)
            a, s = [x for x in steps if x[0] <= t][-1]
            phone_on(c, S[name].at(s + t - a), 190); side(ImageDraw.Draw(c), c, t); return c
        return f

    def pair_side(d, c, t):
        fake = t >= 8.5
        y = rich(d, (760, 70), "Two photos: torch on, torch off", 46, 1050)
        for i, (k, lab) in enumerate((("fake" if fake else "genuine", "torch on"), ("fake" if fake else "genuine", "torch off"))):
            p = photo(k, i == 0); c.paste(p, (760 + i * 540, y + 22), rounded(p, 16))
            d.text((760 + i * 540, y + 30 + p.height), lab, font=font(28), fill=MUTED)
        y += 22 + 350 + 62
        d.text((760, y), "Fake tape" if fake else "Genuine tape", font=font(56, True), fill=RED if fake else GREEN)
        if t > (10.4 if fake else 2.4):
            rich(d, (760, y + 80), "Returns 11% of the light genuine tape should. Same truck, same torch: FAIL." if fake
                 else "The number plate is the ruler. Tape as bright as it should be: PASS.", 38, 1050, MUTED, False)

    @lru_cache(None)
    def photo(kind, flash):
        im = Image.open(root / f"data/synthetic/rear_{kind}_{'flash' if flash else 'noflash'}.jpg").convert("RGB")
        return im.resize((510, round(510 * im.height / im.width)), Image.LANCZOS).crop((0, 0, 510, min(350, round(510 * im.height / im.width))))

    pdone = M["patrol"]["done"]

    snap = Image.new("RGB", (960, 540), (14, 18, 24))          # the app's own snapshots: a stopped truck with good tape, and one without
    for x, track in ((0, 3), (485, 5)):
        im = Image.open(root / f"data/demo/patrol_snap_{track}.jpg").convert("RGB")
        snap.paste(im.resize((475, round(475 * im.height / im.width)), Image.LANCZOS).crop((0, 0, 475, 540)), (x, 0))

    def patrol(t, dur):
        # 5.4 s of the dashcam clip beside the app, then the app's own result and evidence
        if t < 5.4:
            s = min(M["patrol"]["go"] - 0.6 + t, pdone - 0.2)
        elif t < 8.6:
            s = pdone + 0.1 + (t - 5.4)
        else:
            s = M["patrol"]["open"] + (t - 8.6) * 1.25
        c = full("patrol", 0)(s, dur)
        if t < 8.6:
            f = Image.fromarray(clip_frames[min(len(clip_frames) - 1, int((6.2 + t * 0.4) * clip_fps))]) if t < 5.4 else snap
            ImageDraw.Draw(c).rounded_rectangle([86, 146, 86 + f.width + 27, 146 + f.height + 63], 20, fill=(12, 17, 24))
            c.paste(f, (100, 160), rounded(f, 10))
            ImageDraw.Draw(c).text((112, 160 + f.height + 8), "Patrol dashcam, synthetic test clip, brightened here" if t < 5.4 else "Two stopped trucks: good tape, and tape that reflects nothing", font=font(27), fill=MUTED)
        return c

    def drive_side(d, c, t):
        y = rich(d, (760, 190), "The driver behind is warned", 62, 1050)
        y = rich(d, (760, y + 24), "A voice alert before the dark truck comes into view, and a safe speed that drops as it gets closer.", 40, 1040, MUTED, False)
        rich(d, (760, y + 40), "Simulated night drive on NH-48 near Vellore, 10× speed", 28, 1040, MUTED, False)

    def report(t, dur):
        g, s = M["report_phone"], M["report_phone"]["send"]
        c = Image.new("RGB", (W, top), BG)
        ph = S["report_phone"].at(g["go"] + t * 1.0 if t < 5.6 else s + (t - 5.6))
        land = M["report_cmd"]["land"]
        cm = S["report_cmd"].at(land - 6.6 + t if t < 6.6 else land + (t - 6.6))
        cm = cm.resize((1290, round(1290 * cm.height / cm.width)), Image.LANCZOS)
        c.paste(cm, (575, 190), rounded(cm, 16))
        d = ImageDraw.Draw(c)
        d.text((575, 60), "A citizen reports a pothole. The control room sees it land.", font=font(42, True), fill=TEXT)
        d.text((575, 122), "Signed on the phone, checked, and routed to the road owner", font=font(30), fill=MUTED)
        phone_on(c, ph, 70); return c

    def words(rows, name="proof", t0=0.5):
        """Big numbers over the dimmed app. rows = [(at_s, big, small, colour)]."""
        base = {}
        def f(t, dur):
            if "im" not in base:
                im = full(name, t0)(3, dur).filter(ImageFilter.GaussianBlur(7))
                base["im"] = Image.blend(im, Image.new("RGB", im.size, BG), 0.86)
            c = base["im"].copy(); n = len(rows); h = (top - 150) // n
            for i, (a, big, small, col) in enumerate(rows):
                k = min(1, max(0, (t - a) / 0.6))
                if k <= 0:
                    continue
                lay = c.copy(); d = ImageDraw.Draw(lay); y = 90 + i * h + int(16 * (1 - k))
                d.text((150, y), big, font=font(76, True), fill=col)
                rich(d, (760, y + 12), small, 37, 1020, TEXT, False)
                c = Image.blend(c, lay, k)
            return c
        return f

    def end(t, dur):
        c = Image.new("RGB", (W, top), BG); d = ImageDraw.Draw(c)
        k = min(1, t / 0.7)
        d.text((W / 2, 300), "NightProof", font=font(130, True), fill=tuple(int(v * k) for v in TEXT), anchor="mm")
        d.text((W / 2, 432), "Every truck already carries the ruler.", font=font(52, True), fill=tuple(int(v * k) for v in AMBER), anchor="mm")
        d.text((W / 2, 560), "nightproof.onrender.com", font=font(44), fill=TEXT, anchor="mm")
        d.text((W / 2, 626), "github.com/bharathvaj125/NightWatch", font=font(36), fill=MUTED, anchor="mm")
        d.text((W / 2, 740), "Team CATALYX  ·  Road Safety Hackathon 2027  ·  Theme 01", font=font(32), fill=MUTED, anchor="mm")
        return c

    def fix(t, dur):
        a, b = M["fix"]["fail"], M["fix"]["pass"]
        return fixf(min(a - 0.5 + t, b - 0.1) if t < 3.6 else b + t - 3.6, dur)

    fixf = full("fix", 0)
    drv = M["drive"]["go"]
    simc = (0.08, 0.11, 0.92, 0.95)
    # (seconds, picture, caption, source line)
    T = [
        (4.4, photos, "Real Indian roads. By day you see the truck. At night you may not.",
         "Photos: B Balaji (CC BY-SA 2.0), Prateek Karandikar and Arvinds2007 (CC BY-SA 4.0), Wikimedia Commons. Plates blanked."),
        (3.4, full("hero", 0.3), "At night, a stopped truck is only its reflective tape.", "Animation from our app. Genuine tape is seen from about 250 m."),
        (4.0, full("hero", M["hero"]["none"] + 0.3), "When the tape is fake, worn or missing, drivers see it too late.", "In one Hyderabad drive, 265 of 1,223 vehicles had no tape or fake tape (Deccan Chronicle, June 2025)."),
        (8.4, full("sim", max(0, M["sim"]["go"] - 0.5), crop=simc), "44,114 people died in rear-end crashes in India in 2025.", "MoRTH 2025 data, all rear-end crashes. Simulator: at 80 km/h you need 128 m to stop; here the truck shows up at 55 m."),
        (15.5, phone("check", [(0, M["check"]["genuine_go"] - 0.3), (8.5, M["check"]["fake_go"] - 0.3)], pair_side), "NightProof turns any phone into a tape tester.", "The real app, checking rendered test photos."),
        (14.5, patrol, "A patrol dashcam finds dark stopped trucks by itself.", "Processing time shortened. Plates are blanked in the evidence photo."),
        (3.2, full("signin", 0.6), "Each road office signs in and sees its own list.", "An office can change only its own items. The server checks every change."),
        (5.5, full("state", M["state"]["pick"] - 0.8), "Command puts it on the map, with the owner, evidence and a draft notice.", "Working app with demo data on real Tamil Nadu roads. Map © OpenStreetMap contributors © CARTO."),
        (5.0, full("state", M["state"]["stretch"] + 0.9), "It also shows tonight's safe speed for every 200 m of road.", "Lowest of: what drivers can see, humps, surface and curves. Stopping distance from the IRC formula."),
        (6.0, extra, "Buses map the road surface, and officers can just ask.", "Simulated bus drive, processing time shortened. Answers come only from the hazard list and the rules file."),
        (8.0, phone("drive", [(0, drv + 6.6)], drive_side), "Drive warns the vehicles coming up behind.", "Voice alerts work in the browser on any phone."),
        (11.0, report, "Anyone can report a hazard, and follow it until it is fixed.", "Both screens recorded together, from the real Report and Command apps."),
        (8.0, fix, "It closes only when a new check shows the danger is gone.", "First check: truck still there, so it stays open. Second check: gone, so it closes."),
        (9.5, words([(0.2, "78% to 95%", "Pilot target: heavy vehicles with working tape on one NH-48 section, in three months", GREEN),
                      (2.6, "29%", "fewer side and rear crashes into taped trailers in the dark, in a US government study", GREEN),
                      (5.0, "₹48,000", "our estimate for an 8-week pilot, using phones and dashcams", AMBER)]),
         "What it can change", "Baseline: Hyderabad drive, June 2025. Study: NHTSA DOT HS 809 222 (2001)."),
        (8.0, words([(0.2, "Today", "A working prototype, tested on rendered photos, a synthetic clip and simulated drives", TEXT),
                     (2.2, "Next", "100 real trucks, dry, wet and dusty, to calibrate the ruler", AMBER),
                     (4.2, "We need", "One patrol car, one RTO team and a lab meter on loan", AMBER)]),
         "Where we are, and what is next", "Field testing on real trucks is the next step."),
        (5.0, end, "", ""),
    ]
    total = sum(x[0] for x in T); print(f"timeline {total:.1f} s")
    assert total <= 119.5, "over the 2 minute limit"

    def band(cap, src):
        b = Image.new("RGB", (W, BAND), (4, 7, 11)); d = ImageDraw.Draw(b)
        if cap:
            d.text((W / 2, 46), cap, font=font(45, True), fill=TEXT, anchor="mm")
            d.text((W / 2, 101), src, font=font(25), fill=MUTED, anchor="mm")
        return b

    dark = 4.4 + 3.4 + 4.0
    crash = dark + 0.5 + 6.6
    wav = cache / "music.wav"; soundtrack(wav, total, [dark, crash, total - 5.0])
    out.parent.mkdir(parents=True, exist_ok=True)
    enc = subprocess.Popen([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
                            "-i", "-", "-i", str(wav), "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
                            "-movflags", "+faststart", "-shortest", str(out)], stdin=subprocess.PIPE)
    done = 0.0
    for dur, pic, cap, src in T:
        b, k0, n = band(cap, src), int(round(done * FPS)), int(round((done + dur) * FPS)) - int(round(done * FPS))
        for i in range(n):
            t = i / FPS
            fr = Image.new("RGB", (W, H), BG); fr.paste(pic(t, dur), (0, 0)); fr.paste(b, (0, top))
            a = np.asarray(fr)
            k = min(1, (i + 1) / 8, (n - i) / 8)                     # quarter-second dip between scenes
            if k < 1:
                a = (a * k).astype(np.uint8)
            enc.stdin.write(a.tobytes())
        done += dur
    enc.stdin.close(); enc.wait()
    print(f"wrote {out} ({out.stat().st_size / 1e6:.1f} MB)")
