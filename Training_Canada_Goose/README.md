# Wildlife Monitoring & Autonomous Drone Survey System

Full implementation of the architecture, organized by layer:

```
wildlife_drone_system/
├── ai_detection_layer/     Layer 1 (mocked) + Layer 2 -- TESTED, RUNS END TO END
├── mission_controller/     Layer 3 -- core logic TESTED, API layer syntax-checked only
├── android_app/            Layer 4 (comms) + Layer 5 (flight) -- UNTESTED, written to the DJI v5 API shape
└── analysis/               Layer 6 (data storage/analysis) -- SQLite export TESTED, R script UNTESTED
```

## What's actually verified vs. what isn't

Being direct about this because it matters for a system that flies a real
aircraft:

| Component | Status |
|---|---|
| `ai_detection_layer/*` | Fully run and tested (see earlier in this conversation) |
| `mission_controller/mission_planner.py` | Fully unit-tested: GPS math, waypoint generation, altitude safety bounds all verified with real assertions |
| `mission_controller/database.py` | Fully integration-tested: detections, missions, telemetry, status transitions, edge cases |
| `mission_controller/main.py` (FastAPI routes) | Syntax-checked only (`py_compile`). Couldn't install FastAPI in this sandbox (no internet) to actually run the server and hit the endpoints. The logic it calls (`mission_planner`, `database`) is tested; the routing/validation glue around it isn't. **Test this yourself with `pytest` or manual `curl` calls before trusting it.** |
| `analysis/export_to_csv.py` | Fully tested against real data |
| `analysis/analyze_missions.R` | **Not run at all** -- no R in this sandbox. Standard RSQLite/dplyr/ggplot2 usage, but verify it runs before relying on it |
| `android_app/**/*.kt` | **Not compiled, not run.** No Android SDK, Gradle, or DJI Mobile SDK library available here. Structurally follows the DJI v5 SDK's documented flow, but the exact waypoint-mission API calls in `MissionExecutor.kt` are flagged as needing verification against DJI's current sample code -- their API has changed across SDK point releases and I can't guarantee the class/method names are current. |

## How the layers connect

1. **`ai_detection_layer/main.py`** runs continuously, watching for animals.
   When a detection clears the confidence threshold, it saves a
   `DetectionEvent` JSON locally (`data/events/*.json`).

2. **To connect it to the Mission Controller**: in
   `ai_detection_layer/config.py`, set `SEND_TO_MISSION_CONTROLLER = True`
   and point `MISSION_CONTROLLER_URL` at your running FastAPI service
   (e.g. `http://<pi-ip>:8000/api/detections`). Install `requests`
   (`pip install requests`) on that side.

3. **`mission_controller/main.py`** receives that POST, re-validates the
   confidence threshold server-side, generates a square-pattern flight
   mission via `mission_planner.py`, and stores it with status `pending`.

4. **`android_app`**'s `MissionPollingService` polls
   `GET /api/missions/pending` every 5 seconds. When a mission comes back,
   it's marked `dispatched` automatically by the server, then the app's
   `MissionExecutor` (once you finish wiring in the real DJI SDK calls)
   flies it and reports `in_progress` → `completed`/`aborted`/`failed`
   plus periodic telemetry back to the Mission Controller.

5. **`analysis/`** reads directly from
   `mission_controller/data/mission_controller.db` for research use --
   either via the tested `export_to_csv.py` or the R script.

## Setup order I'd recommend

1. Get `ai_detection_layer` running standalone first (already done).
2. Get `mission_controller` running: `pip install -r mission_controller/requirements.txt`,
   then `cd mission_controller && uvicorn main:app --reload`. Hit
   `http://localhost:8000/docs` for the interactive API explorer, and try
   posting a fake detection by hand before wiring up the real AI layer.
3. Connect Layer 2 → Layer 3 by flipping `SEND_TO_MISSION_CONTROLLER`.
4. Only after 1-3 are solid, move to the Android app in Android Studio --
   it's the piece most likely to need real debugging since it's untested
   here and depends on hardware (RC, aircraft, DJI account) I don't have
   access to.
5. Point `analysis/` at the resulting database once you have real flight
   data to look at.

## Safety notes carried through the code

- Altitude is validated in **two independent places**: server-side in
  `mission_planner.generate_square_survey_mission()` and again client-side
  in `MissionExecutor.validateMission()` on the Android app. Never remove
  either check.
- `config.ONE_ACTIVE_MISSION_AT_A_TIME` (Mission Controller) and the
  `missionInProgress` flag (Android service) independently prevent
  launching a second mission while one is already flying.
- Every mission requires a `return_to_home` waypoint or `MissionExecutor`
  refuses to fly it.
