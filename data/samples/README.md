# Field samples: how to capture them

These are the only results that count as evidence. Aim for at least 30 vehicles before 19 Dec.

## Rear check pairs

Where: a truck lay-by, dhaba or depot at night (ask the driver first; explain it is a tape check, no fine).
Phone: any Android phone with Chrome; note the model.

1. Stand straight behind the vehicle, 5 to 10 m away, plate in the middle of the frame.
2. Use the Drive app's **Self-check** (it takes both photos), or the phone camera:
   one photo with the torch on, then one with the torch off, without moving. Flash photos must not be
   blurred; brace your elbows.
3. Name them `<id>_flash.jpg` and `<id>_noflash.jpg`, put them in this folder.
4. Note the truth for each vehicle: is the rear tape genuine and covering what Rule 104 asks? Check by eye
   up close and, where possible, with the reference card (a strip of certified AIS-090 tape held next to it).

## labels.csv

```
id,flash,noflash,vehicle_class,compliant,condition,phone,notes
t001,t001_flash.jpg,t001_noflash.jpg,heavy,yes,dark,Redmi Note 13,new tape both sides
t002,t002_flash.jpg,t002_noflash.jpg,heavy,no,streetlight,Redmi Note 13,faded red only
```

- `vehicle_class`: heavy, tractor, three_wheeler, car, two_wheeler
- `compliant`: yes / no (your up-close judgement, not the app's)
- `condition`: dark, streetlight, rain, dusty, other

Then run `python scripts/run_eval.py --field-only`. Wrong calls are saved with their annotated image in
`results/failures/`; put the worst ones in the deck as "where it fails".

## Calibration

Put 5 or more pairs of vehicles with **known genuine** tape (new tape, or tape that passed the card test) in
`calibration/` and run `python scripts/calibrate.py data/samples/calibration/`. This replaces the published
ratio priors with measured ones in `config/calibration.json`.

## Vibration and patrol

- Vibration: run the Drive app's **Record road** on a bus or van for 20 minutes, phone in a holder. Note where
  the real humps and potholes are (lat/lon or landmarks) to check against.
- Patrol: a 2 to 5 minute night dashcam clip along a highway shoulder with parked trucks, plus a GPS log
  (any GPS logger app exporting CSV with t, lat, lon, speed). Upload both in Command → Analyse.

Do not upload faces or plates to public places; the repo is public.
