"""
schemas.py
-----------
Pydantic models defining the API's request/response contracts.

Requires `pip install pydantic` (bundled with fastapi). These models are
what give you automatic request validation and the interactive /docs page
that FastAPI generates for free.
"""

from typing import List, Optional

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Incoming from the AI Detection Layer (Layer 2 -> Layer 3)
# ---------------------------------------------------------------------------

class DetectionItem(BaseModel):
    """One individual detected object within a frame."""
    label: str
    confidence: float = Field(ge=0.0, le=1.0)
    bbox: List[float]  # [x1, y1, x2, y2]


class DetectionEventIn(BaseModel):
    """
    Mirrors the DetectionEvent JSON produced by ai_detection_layer/event_emitter.py.
    This is the exact payload posted to POST /api/detections.
    """
    timestamp: str
    frame_path: str
    detections: List[DetectionItem]
    max_confidence: float = Field(ge=0.0, le=1.0)
    triggered_mission: bool

    # Optional camera GPS. IGNORED for flight: missions always launch from the
    # station position saved via /api/home (the station is mobile).
    camera_lat: Optional[float] = None
    camera_lon: Optional[float] = None

    # Extra context from the AI layer (stored in the raw event JSON on the
    # Pi; not currently saved in the controller's database).
    camera_id: Optional[str] = None
    species_counts: Optional[dict] = None


class HomeIn(BaseModel):
    """Station (launch point) position, entered each time the station is moved."""
    lat: float = Field(ge=-90.0, le=90.0)
    lon: float = Field(ge=-180.0, le=180.0)
    source: str = "manual"          # manual | drone_gps


class ManualTriggerIn(BaseModel):
    """Request body for POST /api/missions/manual (a human-initiated mission)."""
    label: str = "manual"                    # e.g. "goose", "deer", "trial_A" -- stored with the event
    notes: Optional[str] = None              # free text for your records
    altitude_m: Optional[float] = None       # override config.DEFAULT_ALTITUDE_M
    leg_length_m: Optional[float] = None     # override config.SURVEY_LEG_LENGTH_M
    home_lat: Optional[float] = None         # override the saved station position
    home_lon: Optional[float] = None


# ---------------------------------------------------------------------------
# Outgoing to the caller of POST /api/detections
# ---------------------------------------------------------------------------

class WaypointOut(BaseModel):
    sequence: int
    latitude: float
    longitude: float
    altitude_m: float
    action: str


class MissionOut(BaseModel):
    id: int
    detection_id: int
    status: str
    home_lat: float
    home_lon: float
    altitude_m: float
    waypoints: List[WaypointOut]
    estimated_duration_s: float
    created_at: str
    dispatched_at: Optional[str] = None
    completed_at: Optional[str] = None
    result_notes: Optional[str] = None
    # Seconds since the mission was created, measured on the Pi's own clock, so the
    # tablet can refuse stale missions without depending on its clock matching the Pi's.
    age_s: Optional[float] = None


class DetectionEventOut(BaseModel):
    """Response to POST /api/detections: acknowledges receipt and, if a
    mission was generated, includes it inline so the caller doesn't need
    a second round trip."""
    detection_id: int
    mission_created: bool
    mission: Optional[MissionOut] = None


# ---------------------------------------------------------------------------
# Incoming from the Android / DJI app (Layer 4 -> Layer 3)
# ---------------------------------------------------------------------------

class MissionStatusUpdate(BaseModel):
    status: str  # dispatched | in_progress | completed | aborted | failed
    result_notes: Optional[str] = None


class TelemetryIn(BaseModel):
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    altitude_m: Optional[float] = None
    battery_percent: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    status: Optional[str] = None
