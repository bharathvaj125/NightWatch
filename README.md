# NightProof

**A truck's number plate tells us whether its reflective tape is real. One phone, two photos, no meter.**

[Live app](https://nightproof.onrender.com) · [Demo video (under 2 min)](data/demo/nightproof_app_demo.mp4) · [Pitch deck](docs/NightProof_Pitch_Deck.pdf) · [Idea document](docs/NightProof_Idea.pdf)

Road Safety Hackathon 2027, CoERS, IIT Madras · Team CATALYX · **Theme 01: Safer Speeds on Rural Roads and Highways**

![Command: where drivers cannot stop in time tonight](docs/img/command.jpg)

## 1. Theme and problem

At night a stopped truck is visible only by the reflective tape on its rear. Indian trucks must carry that tape
(CMVR Rule 104), but much of it is fake, worn or missing, and nobody at the roadside can tell which. Drivers who keep to the
speed limit then see the truck too late to stop.

| | | |
|---|---|---|
| ![Trailer on a rural road](data/real/trailer_rural_road.jpg) | ![Truck crash on NH-32](data/real/truck_crash_nh32.jpg) | ![NH-48 at dusk](data/real/nh48_dusk.jpg) |

Real Indian roads: a loaded trailer with no visible tape on its rear, a truck that hit the median on NH-32, and NH-48 at dusk. Photographers and
licences: [`data/real/CREDITS.md`](data/real/CREDITS.md).

- Rear-end crashes killed **44,114** people in India in 2025, out of 1,84,769 road deaths (MoRTH).
- In one Hyderabad drive, **265 of 1,223** vehicles had no tape or fake tape (Deccan Chronicle, June 2025).
- Fake tape seized in Noida returned only **12% to 30%** of the required light (IANS / Lokmat Times, August 2025).
- In a US government study, tape cut side and rear crashes into trailers in the dark by **29%** (NHTSA DOT HS 809 222, 2001).

**Who it protects:** drivers and riders coming up behind trucks on unlit highways and village roads. The pilot area is Tamil Nadu,
starting with NH-48 near Vellore.

## 2. Solution overview

Every registered vehicle already carries a piece of certified reflective film of a known size: its **high security number plate**.
NightProof uses the plate as the ruler. If the tape is far dimmer than the plate in the same torch photo, the tape is bad.

| App | Who uses it | What they get |
|---|---|---|
| **Drive** | truck and car drivers | A spoken warning before a dark truck, hump or pothole; a tape check with the phone torch |
| **Report** | anyone | Send a hazard with a signed photo, even offline, and follow it until it is fixed |
| **Command** | NHAI, Highways, Rural Development, Highway Patrol, RTO | A map of where drivers cannot stop in time, a work list for their own roads, the evidence and a drafted notice |

A hazard closes **only when a new measurement shows it is gone**.

### Sign in to Command

Drivers and citizens need no account. Offices sign in, see their own list, and can change only their own items; the server enforces
this. The demo offices share one password, **`NightWatch2027`**, which the sign-in page also shows.

| Username | Office | Can change |
|---|---|---|
| `state` | Road Safety Cell | everything |
| `nhai-vellore` | NHAI PIU Vellore | NH-48 Chennai to Krishnagiri |
| `patrol` | TN Highway Patrol | urgent items, dark trucks, obstructions |
| `rural-roads` | TN Rural Development | village roads |
| `rto` | RTO Enforcement | vehicles that failed the tape check |

`python scripts/add_user.py` adds a real office. Passwords are stored as salted PBKDF2 hashes in `config/users.json`. Delete the demo
offices from that file before a real deployment.

### How to read the map

The colour answers one question: *can a driver at the speed limit stop in time tonight?* **Green:** yes. **Orange:** the limit is up to
10 km/h too fast. **Red:** it is more than 10 km/h too fast. Click a red piece to see the safe speed and the reason.

## 3. How it works

| | |
|---|---|
| ![Tape check on a phone](docs/img/check.jpg) | ![Warning in the Drive app](docs/img/drive.jpg) |

**Tape check** (`nightproof/vision/`)
1. Take two photos a second apart, torch on and torch off. Their difference is the light the truck *returns*, so street lights cancel out.
2. Find the number plate. Its brightness is the reference.
3. Find the reflective segments and compare each with the plate, allowing for its colour.
4. Score = 100 × (0.8 × brightness-weighted tape coverage + 0.2 × working lamps). **Pass 70 or more, warn 40 to 69, fail below 40.**

**Dark truck finder** (`nightproof/patrol/`) reads a patrol car's dashcam. The plate's size in pixels gives the distance, the change in
distance gives the closing speed, and a closing speed near the patrol's own speed means the truck is stopped. Plates are blanked in the
saved evidence.

**Safe speed** (`nightproof/speed/`) is worked out for every 200 m. It is the lowest of: the speed at which a driver can stop within the
distance they can see (IRC formula, 2.5 s reaction), the speed for humps, the surface, and the curve.

**Road surface** (`nightproof/vibration/`) finds humps, potholes and rough road from a phone's motion sensor in a bus or van.

**Trust** (`nightproof/ledger/`) Each report is signed on the phone. The server checks the signature, age, position, duplicates and photos
taken of a screen, sends the hazard to the office that owns that road, and keeps every step in its history.

## 4. Setup and run

Python 3.12 or newer. No API keys or other services are needed.

```
git clone https://github.com/bharathvaj125/NightWatch.git
cd NightWatch
pip install -r requirements.txt
python app.py
```

Open http://localhost:8000. The first start takes about a minute, because it builds the demo data by running the real pipelines.

**A two-minute tour for reviewers**
1. Open **Sign in**, choose *NHAI PIU Vellore*, and sign in.
2. Press **Show me** to open the most urgent dark truck with its evidence, then assign it.
3. In **Check**, run *Sample: fake tape* and *Sample: genuine*, then *Use demo clip*.
4. Open http://localhost:8000/drive/ and press **Try a demo drive**.

**On a phone:** the camera and torch need HTTPS. Use the live site, or run `python app.py --https` on the same Wi-Fi and open the address
it prints. Torch control needs Chrome on Android; other phones use two separate photos.

| Command | What it does |
|---|---|
| `python -m pytest -q` | 27 tests, about 35 s |
| `python scripts/run_eval.py` | rebuilds the numbers in `results/eval.md` |
| `python scripts/record_demo_video.py` | re-records the demo video from the running app |
| `python scripts/calibrate.py data/samples/calibration/` | replaces published tape values with measured ones |

**Deploy:** `render.yaml` deploys it on Render's free plan. The free plan sleeps when idle, so the first visit can take about a minute, and live
reports are cleared on restart. Set `NIGHTPROOF_SECRET` to keep people signed in across restarts, and `NIGHTPROOF_DEMO=0` to start
without demo data.

## 5. Data and components

| Data | Source | Evidence of field accuracy? |
|---|---|---|
| `data/synthetic/` truck rears, tape cards, a bus drive | rendered by our own code (`nightproof/synth.py`) | No |
| `data/demo/` dashcam clip | rendered by our own code | No |
| `data/demo/routes.json` ten Tamil Nadu roads, 1,796 km | OpenStreetMap contributors (ODbL), through the OSRM demo server | Real road shapes; the hazards on them are demo data |
| `data/real/` eight photos of Indian trucks and roads | Wikimedia Commons, CC BY and CC BY-SA ([credits](data/real/CREDITS.md)) | No. They show the problem, and test that unsuitable photos are refused |
| `data/samples/` | field photo pairs; the folder explains how to take them | Yes, once collected |

**Open-source software:** FastAPI, Uvicorn, NumPy, OpenCV, Pillow, cryptography, MapLibre GL JS, qrcode-generator, pytest. The Inter font.
**Maps and search:** OpenStreetMap, CARTO basemaps, Esri World Imagery, Photon by komoot.
**Model:** the **Ask** tab answers from fixed rules. With an API key it can use Claude by Anthropic for free-form, Tamil and Hindi questions.
No machine-learning model is used to judge tape or find trucks.
**Standards:** CMVR Rules 50 and 104, AIS-090, IRC:66 (sight distance), IRC:99 (humps), IRC:73 (curves), S.O. 1522(E) (speed limits). Summaries are in
[`rules/rules.md`](rules/rules.md).

Office names are examples, not a real directory.

## 6. Results

**These tests use rendered images and simulated drives. They show the code does what it was designed to do, not how accurate it is on real
trucks. Field testing has not been done yet.**

| Test | Result |
|---|---|
| Tape check, 54 rendered photo pairs (genuine, fake, worn, missing, painted, partly covered) | 54 of 54 correct, 0 false alarms, about 0.6 s each |
| Tape beside a reference card, 24 shots | mean error 0.001 |
| Humps and potholes, 15 simulated drives at 30, 45 and 60 km/h | 97.8% of humps and 100% of potholes found, 0 false events |
| Dashcam clip, 33 s at 60 km/h, four vehicles | both dark stopped trucks found; the stopped truck with good tape and the moving car were not flagged |
| Eight real road photos, each given alone and as a fake "pair" | all 16 refused with a request for a proper torch pair; none got a score |
| Blur, JPEG compression, 4° tilt, half brightness, camera shift | handled, or the app asks for a new photo; it does not guess |

**Where it fails**
- **Thresholds are not calibrated on real tape yet.** They start from published values. The seeing distances (250 m for good tape, 55 m for none) are our model.
- **No usable plate, no ruler.** Muddy, missing or old-style plates need the reference card.
- **Overexposed plate.** A torch too close washes the plate out. The app warns and asks for another photo.
- **Two trucks in one line of sight** beyond about 150 m are seen as one.
- **Every dashcam needs its blur value set once.**
- **A loose phone** gives false humps. It must be fixed to the vehicle.
- **Rain and dust** have not been tested on real roads.
- **Report checks prove a photo is fresh and from that place,** not what it shows. An officer still looks at it.

Features we plan but have not built: live vehicle-to-vehicle warnings, links to eDAR crash records, automatic challans, and toll-plaza cameras.

## 7. Demo and pitch

- **Video:** [`data/demo/nightproof_app_demo.mp4`](data/demo/nightproof_app_demo.mp4). Every screen in it is this code running.
- **Pitch deck:** [`docs/NightProof_Pitch_Deck.pdf`](docs/NightProof_Pitch_Deck.pdf)
- **Idea document:** [`docs/NightProof_Idea.pdf`](docs/NightProof_Idea.pdf)
- **Live app:** https://nightproof.onrender.com

## 8. Team

Chennai Institute of Technology

| Member | Role |
|---|---|
| Bharathvaj S | Team lead |
| Keerthana R | Team member |
| Lingesh R | Team member |

## Repository

```
app.py          starts the server
nightproof/     vision, patrol, speed, vibration, ledger, sign-in (auth.py), Ask (copilot/), API (server.py)
web/            story page, Command, Drive and Report (plain JavaScript, no build step)
config/         office accounts
rules/          the rules the Ask tab may quote
scripts/        tests on data, demo video, calibration, accounts
tests/          pytest
data/ results/  demo data, samples, measured results
```
