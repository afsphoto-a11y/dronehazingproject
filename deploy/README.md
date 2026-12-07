# Pi deployment (Raspberry Pi 5, Raspberry Pi OS Bookworm 64-bit)

## First-time setup
1. Power off, plug both Camera Module 2 NoIR ribbons into CAM0 and CAM1, power on.
2. `git clone <repo>` (or `git pull`) on the Pi, then `cd` into it.
3. `bash deploy/setup_pi.sh` (installs everything, starts both services, enables start on boot).
4. Every time the station is moved, set its position: open `http://<pi>:8000/trigger`, paste the coordinates (or use "Set from drone GPS" in the Android app). No mission can be created until this is done.
5. Optional, only if the Pi doesn't already host its own Wi-Fi:
   `bash deploy/setup_hotspot.sh "NetworkName" "password"` (Pi becomes 192.168.1.50).

## Every time the station is moved
Set the new launch position, otherwise no mission can be created (and the app refuses to fly if the aircraft
is > 20 m from the saved position):
- Phone: `http://<pi-address>:8000/trigger` > paste coordinates (long-press the spot in Maps) > SAVE, or
- Android app: **Set station position from aircraft GPS**, or
- Pi terminal: `python mission_controller/trigger.py --set-home "39.6837, -75.7497"`

## Check it works
- `curl localhost:8000/health` -> `{"status":"ok"}`
- `journalctl -u wildlife-detector -f` -> should say both cameras started and both models loaded.
- `cd ai_detection_layer && ../venv/bin/python test_images.py ../Training_Canada_Goose/valid/images/*.jpg`
- Phone on the Pi's Wi-Fi: open `http://192.168.1.50:8000/trigger`.

## Starting a flight by hand (no camera detection)
- Phone: `http://<pi-address>:8000/trigger` (set station position, pick label, add notes, press the button).
- Pi terminal: `python mission_controller/trigger.py --label goose --notes "trial 12"`
- Only one mission can be active at a time; a second request is refused until the app reports
  `completed`, `aborted`, or `failed` (or the mission expires after 30 minutes).

## Where data goes
- `ai_detection_layer/data/events/*.json`: one file per detection (camera, species, confidence, boxes).
- `ai_detection_layer/data/captured_frames/`: raw and annotated frames (never auto-deleted; offload them, see below).
- `mission_controller/data/mission_controller.db`: detections, missions (manual ones have `frame_path = "manual"`), telemetry.

## Settings without editing code
Edit the service file, uncomment an `Environment=` line, then
`sudo systemctl daemon-reload && sudo systemctl restart wildlife-detector`.
Useful: `WILDLIFE_CONF` (confidence threshold), `WILDLIFE_EVENT_COOLDOWN`, `WILDLIFE_MISSION_COOLDOWN`,
`WILDLIFE_DATA_DIR` (put data on a USB SSD), `WILDLIFE_SAVE_EMPTY_EVERY` (also save empty frames for retraining).

## Keeping all your data (offload)
Nothing is deleted on the Pi. If free space drops under 2 GB it stops saving images (events still log)
and prints a warning.

    bash deploy/offload.sh /media/<you>/<usb-drive>/wildlife      # USB drive / SSD
    bash deploy/offload.sh you@your-laptop:/path/to/wildlife       # over the network (ssh)

Frames are moved only after rsync copies them successfully; events and a snapshot of the mission
database are copied. Easiest long-term setup: plug a USB SSD into the Pi, mount it, and set
`WILDLIFE_DATA_DIR=/mnt/ssd/wildlife` in the detector service so frames land there to begin with.

Nightly offload at 2 AM (`crontab -e`):

    0 2 * * * bash /home/<you>/dronehazingproject/deploy/offload.sh /media/<you>/<usb-drive>/wildlife >> /tmp/offload.log 2>&1

## Updating the Pi after a code change
    cd ~/dronehazingproject && git pull
    sudo systemctl restart wildlife-controller        # setup_pi.sh does not need re-running
    curl localhost:8000/health

## Stuck mission (tablet crashed mid-flight)
A new mission is refused while one is active. Clear it (find the id with `curl localhost:8000/api/missions?limit=1`):

    curl -X POST localhost:8000/api/missions/<ID>/status -H 'Content-Type: application/json' -d '{"status":"aborted"}'
