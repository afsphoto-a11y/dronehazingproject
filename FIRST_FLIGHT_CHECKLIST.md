# First-flight checklist

Do these in order. Don't skip to the next stage until the current one behaves.

## Stage 0: Pi (no drone needed)
- [ ] `curl localhost:8000/health` prints `{"status":"ok"}`
- [ ] Phone on the Pi's Wi-Fi: `http://<pi>:8000/trigger` loads; shows "Station position NOT SET"; START MISSION is greyed out
- [ ] Enter coordinates, press SAVE: it turns green; START MISSION becomes available
- [ ] Reboot the Pi: the position is still there (it is saved to `mission_controller/data/home.json`)
- [ ] Cameras not installed yet? `sudo systemctl stop wildlife-detector` (it restarts every 10 s forever without cameras)

## Stage 1: aircraft on the ground, PROPELLERS OFF
- [ ] App shows: DJI registered, Aircraft connected, GPS sats >= 10, battery %, Pi reachable
- [ ] "Set station position from aircraft GPS" works; the Pi's /trigger page shows the new position
- [ ] Save a position ~50 m away on /trigger, start a mission, ARM: the app must **refuse** ("aircraft is N m from the station position")
- [ ] ARM shows a confirmation; ABORT disarms; it is disarmed again after any mission attempt

## Stage 2: first real flight (open field, you holding the controller)
- [ ] Station position set from the aircraft's own GPS
- [ ] Camera in Photo mode, battery > 80%, no people nearby, aircraft in sight
- [ ] Start a SMALL mission: altitude 6, side 8 (the two boxes on /trigger; or `python trigger.py --altitude 6 --leg 8`)
- [ ] Watch the first move: after climbing it should head **north-east** (the first corner). If it goes anywhere else: **ABORT**, then tell me
- [ ] Practise once during the flight: press ABORT (it should hover and give you the sticks) and, on another flight, the controller's RTH button
- [ ] It returns over the station, lands, status shows `completed`

## Stage 3: normal use
- [ ] Default 20 m square at 5 m, then detections triggering missions

Rules of thumb: stay within the local drone rules (visual line of sight, no flying over people); if anything looks wrong,
press ABORT or the controller's RTH button first and ask questions after.
