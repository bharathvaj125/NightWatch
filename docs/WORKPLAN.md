# Work plan to submission (20 Dec 2026, 11:59 PM IST)

## Built (in this repo)

| Module | Folder | Checked by |
|---|---|---|
| Rear tape and lamp check, reference card | `nightproof/vision` | tests, `run_eval.py` |
| Safe speed per stretch | `nightproof/speed` | tests (IRC values) |
| Hazard ledger, routing, photo checks | `nightproof/ledger` | tests |
| Hump, pothole, roughness | `nightproof/vibration` | tests, `run_eval.py` |
| Patrol dark-truck finder | `nightproof/patrol` | demo clip |
| Officer copilot | `nightproof/copilot`, `rules/rules.md` | tests (offline) |
| API and demo data | `nightproof/server.py`, `nightproof/demo.py` | tests |
| Command, Drive, Report apps | `web/` | browser |

## What the team must do in the field (the part code cannot do)

| When | Who | Task | Output |
|---|---|---|---|
| 16–17 Dec night | 2 people | 30+ rear pairs at a truck lay-by, labelled (protocol in `data/samples/README.md`) | `data/samples/` + `labels.csv` |
| 17 Dec | 1 person | 5+ known-genuine pairs, run `scripts/calibrate.py` | `config/calibration.json` |
| 17 Dec | 1 person | 20 min bus ride with Record road; note real humps/potholes | a vibration CSV |
| 17–18 Dec night | 2 people | 3 min dashcam clip past parked trucks + GPS log | clip in Analyse |
| 18 Dec | all | `python scripts/run_eval.py`; put real numbers and failure images in the deck | `results/eval.md` |
| 18–19 Dec | 1 person | Demo video (≤ 5 min): Command map → dark truck → Drive warning → self-check → Report → verify-to-close | video |
| 19 Dec | 1 person | Deck: problem, plate-as-ruler, live demo shots, field results, where it fails, pilot plan | PDF |
| 20 Dec before noon | lead | Submit on Unstop; leave 12 h margin | submission |

## If time runs short, drop in this order

Copilot Claude mode → patrol on real video (keep the synthetic demo, labelled) → vibration field drive.
Never drop the field rear pairs: they are the only evidence.
