# NightProof

**Night visibility you can measure, on every vehicle and every road.**
Road Safety Hackathon 2027 (IIT Madras CoERS), Theme 01. Team CATALYX.

At night a driver on low beam sees an unlit truck rear at about 55 m. Stopping from 80 km/h takes about 128 m.
Reflective tape is meant to close that gap, but much of it on Indian roads is fake, worn or missing, and nobody
can tell which from the roadside. NightProof measures it with a phone: **the vehicle's own number plate is
the ruler.** HSRP plates carry certified retro-reflective film of a known size, so one torch photo shows how
bright the tape is compared with the plate, how big the vehicle is, and how far away it is.

The same measurement feeds one hazard ledger shared by drivers, citizens, patrols and road agencies. An item in
the ledger closes **only when a new measurement shows it fixed**.

> The app name is a setting: `NIGHTPROOF_BRAND=NightWatch python app.py` renames every screen.

---

## 1. What it does

Four parts, one ledger:

| Part | Who | What it does | Status |
|---|---|---|---|
| **Drive** (`/drive/`) | drivers, fleets | Navigation-style 3D map that follows the car (heading up); banner counting down to the next hazard; legal, posted and *safe-tonight* speed signs; voice warning of dark trucks, humps and potholes; self-check of your own rear with the phone torch; records road roughness from a bus or van | working |
| **Report** (`/report/`) | citizens | In-app photo only, signed on the phone with location and time; map of open hazards already reported nearby; offline queue; a tracker for each report (reported, assigned, fix reported, verified fixed) | working |
| **Watch** (patrol dashcam, vibration uploads) | NHAI patrol, RTO, transport fleets | Finds stopped heavy vehicles that return little light from a night dashcam clip; finds humps, potholes and rough road from phone motion | working on recorded data |
| **Command** (`/command/`) | NHAI, TN Highways, TN Police, RTO | Google-style vector map of every Tamil Nadu pilot road (map, satellite, night; 3D tilt; small markers that group when zoomed out; heatmap), coloured by safe speed vs posted like traffic lines; search for hazards, km or places; right-click anywhere for the safe speed there; speed profile along the road; action queue; evidence; owner routing; draft notices; verify-to-close; before/after proof; officer copilot | working |

### The 16 features and how far each is built

| # | Feature | Tier |
|---|---|---|
| 1 | Rear tape and lamp check from a flash / no-flash pair, plate as ruler | **working on real input** |
| 2 | Fake-tape test with a reference card | **working on real input** |
| 3 | Safe speed per 200 m stretch (IRC stopping sight distance vs measured seeing distance) | **working** |
| 4 | Hazard ledger with merge, confirm and verify-to-close | **working** |
| 5 | Patrol dashcam finder for dark stopped trucks | prototype on recorded (synthetic) video |
| 6 | Hump, pothole and roughness detection from phone motion | prototype on recorded (synthetic) logs |
| 7 | Live V2V-style warning between apps | deck only |
| 8 | Photo originality checks (signature, freshness, GPS, motion, screen-photo, duplicates) | **working** |
| 9 | Owner routing (NHAI, state PWD, PMGSY contractor, RTO via VAHAN) | prototype, illustrative directory |
| 10 | Before / after proof per stretch | prototype |
| 11 | eDAR crash linking | deck only (needs MoRTH data access) |
| 12 | Fleet and insurer scoring | deck only |
| 13 | Officer copilot with citations (English offline; Tamil and Hindi with Claude) | prototype |
| 14 | Toll-plaza and weighbridge camera mode | deck only |
| 15 | Challan integration under Rule 167A | deck only |
| 16 | Driver voice alerts | prototype |

Everything shown in the demo video runs from this repo.

## 2. How the measurement works

**Rear check** (`nightproof/vision/`).
1. Two frames a second apart: torch on, torch off. Their difference is the light the rear *returns*; street lights
   and lamps cancel out.
2. Find the plate (white or yellow, plate-shaped, with characters). Its brightness is the reference.
3. Find reflective segments in the rear area; drop plate letters, lit lamps and specks.
4. Each segment's quality = (segment brightness / plate brightness) / genuine ratio for its colour, capped at 1.
   Genuine ratios start from published values (red 0.27, yellow 0.67, white 1.0 of the plate) and are replaced by
   `scripts/calibrate.py` with measured ones.
5. Score = 100 × (0.8 E + 0.2 L), where E = quality-weighted coverage / required coverage and L = working
   lamps share (left out when the engine is off). **Pass ≥ 70, Warn 40–69, Fail < 40.**
6. Seeing distance ≈ 250 m × (returned light vs compliant)^¼, floor 55 m (FHWA dark-object figure).

**Why the score changed from our first design.** The research doc used 0.5 C + 0.3 ratio + 0.2 L. On test
scenes, a rear fully covered in fake tape (12% as bright as genuine) scored 76 and *passed*, because coverage
dominated. Weighting coverage by quality makes fake tape count as 12% coverage: it now fails (≈ 31).

**Reference card** (`check_tape`). Hold a strip of certified tape next to the suspect tape and take the pair.
Suspect / card brightness: ≥ 0.7 genuine, 0.5–0.7 doubtful, below fake or worn.

**Safe speed** (`nightproof/speed/`). For each 200 m stretch, the binding limit is the lowest of: stopping within
the seeing distance of an open dark-vehicle hazard (IRC SSD = 0.278 V t + V²/254f, t = 2.5 s); slowing to 25
km/h before a hump (seen at 120 m marked, 35 m unmarked); surface caps (rough 60, potholed 40); curve speed
√(127 R (e + f)) from the road geometry. Shown next to the legal limit (S.O. 1522(E)) and the posted limit.

**Patrol finder** (`nightproof/patrol/`). Uses the plate twice: its pixel size gives distance (HSRP 340 × 200 mm),
and distance over time gives closing speed, which separates stopped vehicles (closing ≈ patrol speed) from moving
ones. Light around the plate compared with a compliant rear gives darkness. Priority = darkness × (speed/100)².
Snapshots blank the plate unless enforcement mode is on.

**Vibration** (`nightproof/vibration/`). Vertical acceleration (projected on gravity), high-passed. Hump: peak
> 0.22 g with the driver slowing below 40 km/h. Pothole: ≥ 0.45 g. Roughness: RMS per 100 m (rough ≥ 0.9,
potholed ≥ 1.8 m/s²). Reads its own CSV, Sensor Logger and phyphox exports, with GPS in the same file or a
separate one. Logs with gravity removed (Sensor Logger's `Accelerometer.csv`, phyphox "linear acceleration") take
the main direction of the jolts as vertical.

**Proof that a report is real** (`nightproof/ledger/originality.py`). The phone signs
`sha256(photo)|lat|lon|time|kind` with an ECDSA P-256 key made on the device (WebCrypto). The server checks the
signature, freshness (15 min, or 72 h if queued offline), GPS accuracy, hand motion, distance from a known road,
screen-photo patterns and near-duplicates. Reporter trust grows when their reports are later confirmed.

## 3. Run it

```
pip install -r requirements.txt
python app.py
```

Open http://localhost:8000 for the **story page**: an animated night road where you can swap genuine and fake tape,
a "will you stop in time?" simulator, the plate-as-ruler demo with a live score gauge, live ledger counters and the
explainer video. From there: http://localhost:8000/command/, http://localhost:8000/drive/ and http://localhost:8000/report/.
On the first start the app builds a **DEMO** ledger (≈ 45 s) by running the real pipelines on synthetic inputs
across Tamil Nadu: nine highway corridors (NH-48 Chennai–Krishnagiri, NH-44 to Salem, Madurai and Kanyakumari, GST Road to
Tiruchirappalli, NH-544 to Coimbatore, NH-87 to Rameswaram, NH-83 to Nagapattinam and more, about 1,800 km in 9,000 stretches
of 200 m) and a village road near Krishnagiri. Every demo row is flagged and the screens show a DEMO banner.
`python scripts/make_tn_routes.py` rebuilds the road geometry.
Set `NIGHTPROOF_DEMO=0` to start empty.

Phones: the camera, torch and motion sensors need HTTPS. On the same Wi-Fi, run `python app.py --https` and open
the address it prints (for example `https://192.168.1.5:8443/drive/`). The certificate is self-made, so the phone
warns once: tap Advanced, then Proceed. A tunnel (for example `cloudflared tunnel --url http://localhost:8000`) works
too. Torch control works in Chrome on Android; elsewhere the self-check falls back to two photos. Once opened, Drive
and Report keep working with no signal (reports wait in a queue and send later). Chrome offers to install them as apps.

Deploy: on Render choose New > Blueprint and pick this repository; `render.yaml` does the rest (free plan,
HTTPS included, so phone cameras and sensors work). The free plan sleeps after 15 idle minutes and keeps no disk,
so the demo ledger is rebuilt at each deploy and live reports are lost on restart. A blueprint made from a public
repository URL does not deploy on push: after each push open the service and choose Manual Deploy > Deploy latest commit.

Other commands:

```
python -m pytest -q                 # 17 tests, about 30 s
python scripts/run_eval.py          # metrics -> results/eval.md
python scripts/make_demo_assets.py  # re-render synthetic samples and the patrol demo clip
python scripts/make_explainer.py    # render the 53-second explainer video (needs: pip install imageio-ffmpeg)
python scripts/calibrate.py data/samples/calibration/
```

Copilot in Claude mode (Tamil and Hindi answers, free-form questions): `ant auth login` or set
`ANTHROPIC_API_KEY`, then restart. Without credentials it answers offline from fixed intents. Either way it answers
only from the ledger and `rules/rules.md`, cites [H12] and rule codes, and says "No data" rather than guess.

## 4. Data

| Folder | What | Evidence? |
|---|---|---|
| `data/samples/` | Field flash / no-flash pairs with labels (`labels.csv`), protocol in its README | **yes** |
| `data/synthetic/` | Rendered rear scenes, card shots, a simulated drive | no: tests the code only |
| `data/demo/` | Road geometry (© OpenStreetMap contributors, ODbL, via the OSRM demo router), synthetic patrol clip | no |

Authorities, contacts and contractors in the demo are **illustrative**, not real directory data.

## 5. Results

From `python scripts/run_eval.py` (full table in `results/eval.md`):

| Test | Result | Kind |
|---|---|---|
| Rear check, 54 rendered pairs (genuine, one lamp, white plate, saturated plate, fake, worn, none, 40% cover, painted) | accuracy 1.00, non-compliant recall 1.00, false alarms 0.00, ≈ 0.6 s per check | synthetic |
| Reference card, 24 shots from 0% to 100% genuine | mean error 0.001 in measured share | synthetic |
| Vibration, 15 drives at 30/45/60 km/h | hump recall 0.98, pothole recall 1.00, 0 false events | synthetic |
| Patrol clip, 33 s, four vehicles | both dark stopped trucks found (closing 55–56 km/h at 60 km/h patrol), compliant truck not flagged, moving car ignored | synthetic |
| Field rear check | **pending**: see `data/samples/README.md` | field |

Synthetic results show the code does what it was designed to do. They do not show field accuracy; the field
table fills in from `data/samples/labels.csv`.

## 6. Where it fails (known limits)

- **Every threshold is an assumption** until field calibration: genuine ratios, the 250 m compliant seeing distance,
  pass/warn cut-offs, vibration g levels. Each lives in `nightproof/config.py` with a comment.
- **Saturated plates.** If the plate is clipped in the flash frame, the ruler is lost; the check warns and uses
  exposure brackets when given more than one flash frame.
- **Patrol: overlapping vehicles at range.** Two trucks on the same line of sight beyond about 150 m merge into one
  track; the demo scene is spaced to avoid this.
- **Patrol: per-camera blur.** Plate size is corrected with a fixed blur value (psf = 2 px²) set for one camera;
  another dashcam needs its own value.
- **Vehicles with no plate or a non-HSRP plate** fall back to the reference card or a manual box.
- **Blurred photos.** Strong hand shake (about 7 px of blur) hides the plate's characters; the check then says
  NO RULER, gives no score and asks for a retake. Tested robust to JPEG compression, 4° tilt, half and 2.5×
  resolution, half brightness, sensor noise and a 15 px shift between the two frames.
- **Phone mounting.** Vibration needs a fixed phone; a phone loose in a pocket gives false humps.
- **Content check skipped.** Photo checks prove a photo is fresh and from the spot, not that it shows a hazard;
  an image model is the next step.
- **Owner routing** uses an illustrative Tamil Nadu directory (NHAI units, TN Highways, TNRRDA, TN Highway Patrol, RTO); a real pilot needs NHAI PIU, Highways division and PMGSY package data.

## 7. Rules it builds on

CMVR Rules 104 (reflective marking, AIS-089 / AIS-090) and 50 (HSRP); S.O. 1522(E) speed limits; Rule 167A
electronic enforcement; IRC:SP:23 / IRC:66 sight distance, IRC:99 humps, IRC:73 curves; PMGSY maintenance
contracts; the Supreme Court's April 2026 order against stopping on highway shoulders; DPDP Act 2023. Summaries
with "check" notes are in `rules/rules.md`.

## 8. Pilot plan

One NH section and one PMGSY road for 8 weeks: RTO night drives at truck lay-bys (rear checks), two buses and a
milk van recording roughness, NHAI route patrol running the dashcam finder, citizen reports from nearby villages.
Measure: dark trucks found per patrol night, share of fleets fixing tape within 15 days, hazards verified fixed,
85th-percentile night speed vs safe speed per stretch, and night rear-end crashes from eDAR before and after.

## Repository

```
app.py                 start the server
nightproof/            vision, speed, vibration, patrol, ledger, copilot, server
web/                   story page, command, drive, report apps (plain JS, Canvas, MapLibre GL)
rules/rules.md         rules the copilot may cite
scripts/               demo assets, evaluation, calibration
tests/                 pytest
data/ results/ docs/   samples, demo data, metrics, work plan
```

## Credits

OpenCV, NumPy, Pillow, FastAPI, Uvicorn, cryptography, MapLibre GL JS, CARTO basemaps (Voyager and Dark Matter vector tiles),
OpenStreetMap contributors (map data), Esri World Imagery (satellite view), Photon by komoot (place search; the
text typed into the Command search box is sent to it), OSRM (route geometry). Optional: Claude by Anthropic for the copilot. Figures from MoRTH, IRC, FHWA and the
Noida reflectivity tests are cited in `rules/rules.md` and the team's research document.
