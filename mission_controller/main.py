"""
main.py (Mission Controller)
------------------------------
FastAPI service implementing Layer 3 (Mission Control) of the architecture.

Endpoints:
    POST /api/detections            <- called by the AI Detection Layer
    GET  /api/detections             for research/monitoring
    GET  /api/missions/pending      <- polled by the Android/DJI app
    POST /api/missions/{id}/status  <- called by the Android/DJI app
    POST /api/missions/{id}/telemetry <- called by the Android/DJI app
    GET  /api/missions/{id}          for research/monitoring & debugging
    GET  /api/missions               for research/monitoring & debugging

Run with:
    pip install -r requirements.txt
    uvicorn main:app --host 0.0.0.0 --port 8000 --reload

Interactive API docs will then be at http://<host>:8000/docs
"""

from typing import List

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse

import config
import database as db
from mission_planner import generate_square_survey_mission, estimate_mission_duration_seconds
from schemas import (
    DetectionEventIn,
    DetectionEventOut,
    ManualTriggerIn,
    MissionOut,
    MissionStatusUpdate,
    TelemetryIn,
    WaypointOut,
)

app = FastAPI(
    title="Wildlife Drone Mission Controller",
    description="Layer 3 of the wildlife monitoring/drone survey architecture.",
    version="1.0.0",
)


@app.on_event("startup")
def on_startup():
    db.init_db()


def _mission_row_to_out(mission_row: dict) -> MissionOut:
    """Converts a raw sqlite row (dict) into the MissionOut response schema."""
    import json
    waypoints_raw = json.loads(mission_row["waypoints_json"])
    return MissionOut(
        id=mission_row["id"],
        detection_id=mission_row["detection_id"],
        status=mission_row["status"],
        home_lat=mission_row["home_lat"],
        home_lon=mission_row["home_lon"],
        altitude_m=mission_row["altitude_m"],
        waypoints=[WaypointOut(**wp) for wp in waypoints_raw],
        estimated_duration_s=mission_row["estimated_duration_s"],
        created_at=mission_row["created_at"],
        dispatched_at=mission_row["dispatched_at"],
        completed_at=mission_row["completed_at"],
        result_notes=mission_row["result_notes"],
    )


# ---------------------------------------------------------------------------
# Detections (from AI Detection Layer)
# ---------------------------------------------------------------------------

@app.post("/api/detections", response_model=DetectionEventOut)
def receive_detection(event: DetectionEventIn):
    """
    Receives a DetectionEvent from the AI Detection Layer. This is the
    hand-off point between Layer 2 and Layer 3.

    Validation performed here (Step 3 of the architecture, "Event
    Validation"):
      1. max_confidence must clear config.MISSION_CONFIDENCE_THRESHOLD
         (a second check independent of whatever threshold the AI layer
         itself used -- defense in depth).
      2. If config.ONE_ACTIVE_MISSION_AT_A_TIME, refuse to launch a new
         mission while one is already pending/dispatched/in_progress.

    The detection is ALWAYS stored, even if it doesn't trigger a mission,
    so nothing is lost for later research analysis.
    """
    db.expire_stale_missions(config.MISSION_EXPIRY_SECONDS)

    detection_id = db.insert_detection(
        detection_timestamp=event.timestamp,
        frame_path=event.frame_path,
        detections=[d.model_dump() for d in event.detections],
        max_confidence=event.max_confidence,
        triggered_mission=event.triggered_mission,
    )

    should_launch = (
        event.triggered_mission
        and event.max_confidence >= config.MISSION_CONFIDENCE_THRESHOLD
    )

    if should_launch and config.ONE_ACTIVE_MISSION_AT_A_TIME and db.has_active_mission():
        should_launch = False
        # Detection is still recorded above; we just don't launch a second
        # overlapping mission. Surface this clearly in the response.
        return DetectionEventOut(detection_id=detection_id, mission_created=False, mission=None)

    if not should_launch:
        return DetectionEventOut(detection_id=detection_id, mission_created=False, mission=None)

    home_lat = event.camera_lat if event.camera_lat is not None else config.HOME_LAT
    home_lon = event.camera_lon if event.camera_lon is not None else config.HOME_LON

    waypoints = generate_square_survey_mission(
        home_lat=home_lat,
        home_lon=home_lon,
        altitude_m=config.DEFAULT_ALTITUDE_M,
        leg_length_m=config.SURVEY_LEG_LENGTH_M,
    )
    duration_s = estimate_mission_duration_seconds(waypoints)

    mission_id = db.insert_mission(
        detection_id=detection_id,
        home_lat=home_lat,
        home_lon=home_lon,
        altitude_m=config.DEFAULT_ALTITUDE_M,
        waypoints=[wp.to_dict() for wp in waypoints],
        estimated_duration_s=duration_s,
    )

    mission_row = db.get_mission(mission_id)
    return DetectionEventOut(
        detection_id=detection_id,
        mission_created=True,
        mission=_mission_row_to_out(mission_row),
    )


@app.post("/api/missions/manual", response_model=DetectionEventOut)
def manual_trigger(req: ManualTriggerIn = ManualTriggerIn()):
    """
    Starts a mission on demand, with no camera detection involved -- for
    scheduled/experimental flights. It is logged as a detection with
    frame_path="manual" and confidence 1.0, so it appears in the same
    tables (and analysis exports) as camera-triggered events, clearly marked.

    Safety rule kept: if a mission is already pending/dispatched/in_progress,
    this is refused (HTTP 409) rather than queuing a second flight.
    """
    db.expire_stale_missions(config.MISSION_EXPIRY_SECONDS)
    if db.has_active_mission():
        raise HTTPException(status_code=409, detail="A mission is already pending or in progress.")

    altitude = req.altitude_m if req.altitude_m is not None else config.DEFAULT_ALTITUDE_M
    leg = req.leg_length_m if req.leg_length_m is not None else config.SURVEY_LEG_LENGTH_M
    home_lat = req.home_lat if req.home_lat is not None else config.HOME_LAT
    home_lon = req.home_lon if req.home_lon is not None else config.HOME_LON

    try:
        waypoints = generate_square_survey_mission(home_lat, home_lon, altitude_m=altitude, leg_length_m=leg)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    duration_s = estimate_mission_duration_seconds(waypoints)

    from datetime import datetime, timezone
    detection_id = db.insert_detection(
        detection_timestamp=datetime.now(timezone.utc).isoformat(),
        frame_path="manual",
        detections=[{"label": req.label, "confidence": 1.0, "bbox": [0, 0, 0, 0],
                     "source": "manual", "notes": req.notes}],
        max_confidence=1.0,
        triggered_mission=True,
    )
    mission_id = db.insert_mission(
        detection_id=detection_id, home_lat=home_lat, home_lon=home_lon, altitude_m=altitude,
        waypoints=[wp.to_dict() for wp in waypoints], estimated_duration_s=duration_s,
    )
    return DetectionEventOut(
        detection_id=detection_id, mission_created=True,
        mission=_mission_row_to_out(db.get_mission(mission_id)),
    )


_TRIGGER_PAGE = """<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Manual trigger</title>
<style>body{font-family:sans-serif;max-width:480px;margin:2em auto;padding:0 1em}
input,select,button{font-size:1.1em;width:100%;padding:.7em;margin:.4em 0;box-sizing:border-box}
button{background:#1a7f37;color:#fff;border:0;border-radius:8px}pre{background:#eee;padding:.7em;white-space:pre-wrap}
#st{font-weight:bold}</style></head><body>
<h2>Start a mission</h2><div id="st">Checking status...</div>
<select id="label"><option>goose</option><option>deer</option><option>manual</option><option>test</option></select>
<input id="notes" placeholder="Notes (trial name, conditions...)">
<button onclick="go()">START MISSION</button><pre id="out"></pre>
<script>
async function st(){try{const r=await fetch('/api/missions?limit=1');const m=await r.json();
document.getElementById('st').textContent=m.length?('Last mission #'+m[0].id+': '+m[0].status):'No missions yet';}catch(e){}}
async function go(){if(!confirm('Start a drone mission now?'))return;
const r=await fetch('/api/missions/manual',{method:'POST',headers:{'Content-Type':'application/json'},
body:JSON.stringify({label:document.getElementById('label').value,notes:document.getElementById('notes').value||null})});
const j=await r.json();document.getElementById('out').textContent=r.ok?('Mission '+j.mission.id+' created. The app will pick it up.'):('Not started: '+(j.detail||r.status));st();}
st();setInterval(st,5000);
</script></body></html>"""


@app.get("/trigger", response_class=HTMLResponse)
def trigger_page():
    """Phone-friendly page with a button that starts a manual mission."""
    return _TRIGGER_PAGE


@app.get("/api/detections")
def get_detections(limit: int = 100):
    return db.list_detections(limit=limit)


# ---------------------------------------------------------------------------
# Missions (consumed by the Android/DJI app)
# ---------------------------------------------------------------------------

@app.get("/api/missions/pending", response_model=MissionOut)
def get_pending_mission():
    """
    Polled by the Android app. Returns the oldest pending mission and marks
    it 'dispatched' so a second poll (or a slow network retry) doesn't
    hand the same mission out twice. Returns 404 if there's nothing to fly.
    """
    db.expire_stale_missions(config.MISSION_EXPIRY_SECONDS)
    mission_row = db.get_next_pending_mission()
    if not mission_row:
        raise HTTPException(status_code=404, detail="No pending missions.")

    db.update_mission_status(mission_row["id"], "dispatched")
    mission_row = db.get_mission(mission_row["id"])  # re-fetch to get dispatched_at
    return _mission_row_to_out(mission_row)


@app.get("/api/missions/{mission_id}", response_model=MissionOut)
def get_mission(mission_id: int):
    mission_row = db.get_mission(mission_id)
    if not mission_row:
        raise HTTPException(status_code=404, detail=f"Mission {mission_id} not found.")
    return _mission_row_to_out(mission_row)


@app.get("/api/missions")
def list_missions(limit: int = 100):
    return db.list_missions(limit=limit)


@app.post("/api/missions/{mission_id}/status")
def update_mission_status(mission_id: int, update: MissionStatusUpdate):
    """
    Called by the Android/DJI app as the mission progresses, e.g.:
        {"status": "in_progress"}
        {"status": "completed", "result_notes": "4 photos captured, RTH normal"}
        {"status": "aborted", "result_notes": "Low battery RTH triggered early"}
    """
    if not db.get_mission(mission_id):
        raise HTTPException(status_code=404, detail=f"Mission {mission_id} not found.")

    try:
        db.update_mission_status(mission_id, update.status, update.result_notes)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    return JSONResponse({"ok": True, "mission_id": mission_id, "status": update.status})


@app.post("/api/missions/{mission_id}/telemetry")
def post_telemetry(mission_id: int, telemetry: TelemetryIn):
    """Called repeatedly by the Android/DJI app during flight (e.g. every 1-2s)."""
    if not db.get_mission(mission_id):
        raise HTTPException(status_code=404, detail=f"Mission {mission_id} not found.")

    db.insert_telemetry(
        mission_id=mission_id,
        latitude=telemetry.latitude,
        longitude=telemetry.longitude,
        altitude_m=telemetry.altitude_m,
        battery_percent=telemetry.battery_percent,
        status=telemetry.status,
        raw_payload=telemetry.model_dump(),
    )
    return JSONResponse({"ok": True})


@app.get("/api/missions/{mission_id}/telemetry")
def get_telemetry(mission_id: int):
    if not db.get_mission(mission_id):
        raise HTTPException(status_code=404, detail=f"Mission {mission_id} not found.")
    return db.list_telemetry_for_mission(mission_id)


@app.get("/health")
def health():
    return {"status": "ok"}
