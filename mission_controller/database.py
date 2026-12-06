"""
database.py
------------
SQLite persistence layer for the Mission Controller. Deliberately built on
Python's built-in `sqlite3` (no SQLAlchemy) to minimize dependencies on the
Raspberry Pi -- this also makes the schema and queries fully transparent
and easy to port to PostgreSQL later (the architecture lists SQLite /
PostgreSQL as interchangeable options) by swapping this one file.

Three tables:
    detections  -- one row per DetectionEvent received from the AI layer
    missions    -- one row per drone mission generated from a detection
    telemetry   -- one row per telemetry ping received while a mission is
                   in flight (GPS position, battery, etc.)
"""

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

DB_PATH = Path(__file__).resolve().parent / "data" / "mission_controller.db"
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

SCHEMA = """
CREATE TABLE IF NOT EXISTS detections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    received_at TEXT NOT NULL,
    detection_timestamp TEXT NOT NULL,
    frame_path TEXT NOT NULL,
    detections_json TEXT NOT NULL,   -- raw list of {label, confidence, bbox}
    max_confidence REAL NOT NULL,
    triggered_mission INTEGER NOT NULL  -- 0/1, mirrors DetectionEvent.triggered_mission
);

CREATE TABLE IF NOT EXISTS missions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    detection_id INTEGER NOT NULL REFERENCES detections(id),
    created_at TEXT NOT NULL,
    status TEXT NOT NULL,             -- pending | dispatched | in_progress | completed | aborted | failed
    home_lat REAL NOT NULL,
    home_lon REAL NOT NULL,
    altitude_m REAL NOT NULL,
    waypoints_json TEXT NOT NULL,     -- ordered list of Waypoint dicts
    estimated_duration_s REAL NOT NULL,
    dispatched_at TEXT,
    completed_at TEXT,
    result_notes TEXT
);

CREATE TABLE IF NOT EXISTS telemetry (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mission_id INTEGER NOT NULL REFERENCES missions(id),
    received_at TEXT NOT NULL,
    latitude REAL,
    longitude REAL,
    altitude_m REAL,
    battery_percent REAL,
    status TEXT,                      -- free-text status from the Android app
    raw_json TEXT                      -- full payload, in case the app sends extra fields
);

CREATE INDEX IF NOT EXISTS idx_missions_status ON missions(status);
CREATE INDEX IF NOT EXISTS idx_telemetry_mission_id ON telemetry(mission_id);
"""


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def get_connection():
    """
    Context manager that yields a sqlite3 connection with foreign keys
    enabled and row access by column name. Commits on success, rolls back
    on exception, always closes the connection.
    """
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    """Creates all tables/indexes if they don't already exist. Safe to call every startup."""
    with get_connection() as conn:
        conn.executescript(SCHEMA)


# ---------------------------------------------------------------------------
# Detections
# ---------------------------------------------------------------------------

def insert_detection(
    detection_timestamp: str,
    frame_path: str,
    detections: List[dict],
    max_confidence: float,
    triggered_mission: bool,
) -> int:
    """Stores a DetectionEvent (as received from the AI Detection Layer). Returns the new row id."""
    with get_connection() as conn:
        cur = conn.execute(
            """INSERT INTO detections
               (received_at, detection_timestamp, frame_path, detections_json, max_confidence, triggered_mission)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (_now_iso(), detection_timestamp, frame_path, json.dumps(detections),
             max_confidence, int(triggered_mission)),
        )
        return cur.lastrowid


def get_detection(detection_id: int) -> Optional[Dict[str, Any]]:
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM detections WHERE id = ?", (detection_id,)).fetchone()
        return dict(row) if row else None


def list_detections(limit: int = 100) -> List[Dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM detections ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Missions
# ---------------------------------------------------------------------------

def insert_mission(
    detection_id: int,
    home_lat: float,
    home_lon: float,
    altitude_m: float,
    waypoints: List[dict],
    estimated_duration_s: float,
) -> int:
    """Stores a newly generated mission with status 'pending'. Returns the new row id."""
    with get_connection() as conn:
        cur = conn.execute(
            """INSERT INTO missions
               (detection_id, created_at, status, home_lat, home_lon, altitude_m,
                waypoints_json, estimated_duration_s)
               VALUES (?, ?, 'pending', ?, ?, ?, ?, ?)""",
            (detection_id, _now_iso(), home_lat, home_lon, altitude_m,
             json.dumps(waypoints), estimated_duration_s),
        )
        return cur.lastrowid


def get_mission(mission_id: int) -> Optional[Dict[str, Any]]:
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM missions WHERE id = ?", (mission_id,)).fetchone()
        return dict(row) if row else None


def get_next_pending_mission() -> Optional[Dict[str, Any]]:
    """
    Returns the oldest mission still in 'pending' status, or None. Used by
    the Android app's polling endpoint (GET /api/missions/pending).
    """
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM missions WHERE status = 'pending' ORDER BY id ASC LIMIT 1"
        ).fetchone()
        return dict(row) if row else None


def has_active_mission() -> bool:
    """
    True if any mission is currently pending, dispatched, or in_progress.
    Used to enforce config.ONE_ACTIVE_MISSION_AT_A_TIME so a burst of rapid
    detections doesn't launch overlapping drone flights.
    """
    with get_connection() as conn:
        row = conn.execute(
            "SELECT COUNT(*) as cnt FROM missions WHERE status IN ('pending', 'dispatched', 'in_progress')"
        ).fetchone()
        return row["cnt"] > 0


def expire_stale_missions(max_age_seconds: float) -> int:
    """Marks unfinished missions older than max_age_seconds as failed. Returns how many."""
    now = datetime.now(timezone.utc)
    expired = 0
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT id, created_at FROM missions WHERE status IN ('pending', 'dispatched', 'in_progress')"
        ).fetchall()
        for row in rows:
            created = datetime.fromisoformat(row["created_at"])
            if (now - created).total_seconds() > max_age_seconds:
                conn.execute(
                    "UPDATE missions SET status = 'failed', completed_at = ?, result_notes = ? WHERE id = ?",
                    (_now_iso(), "expired: not completed in time", row["id"]),
                )
                expired += 1
    return expired


def update_mission_status(
    mission_id: int,
    status: str,
    result_notes: Optional[str] = None,
) -> None:
    """
    Updates a mission's status. Automatically stamps `dispatched_at` when
    transitioning to 'dispatched' and `completed_at` when transitioning to
    a terminal state, so you get an audit trail for free.
    """
    valid_statuses = {"pending", "dispatched", "in_progress", "completed", "aborted", "failed"}
    if status not in valid_statuses:
        raise ValueError(f"Invalid status '{status}'. Must be one of {valid_statuses}.")

    with get_connection() as conn:
        if status == "dispatched":
            conn.execute(
                "UPDATE missions SET status = ?, dispatched_at = ?, result_notes = ? WHERE id = ?",
                (status, _now_iso(), result_notes, mission_id),
            )
        elif status in {"completed", "aborted", "failed"}:
            conn.execute(
                "UPDATE missions SET status = ?, completed_at = ?, result_notes = ? WHERE id = ?",
                (status, _now_iso(), result_notes, mission_id),
            )
        else:
            conn.execute(
                "UPDATE missions SET status = ?, result_notes = ? WHERE id = ?",
                (status, result_notes, mission_id),
            )


def list_missions(limit: int = 100) -> List[Dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM missions ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Telemetry
# ---------------------------------------------------------------------------

def insert_telemetry(
    mission_id: int,
    latitude: Optional[float] = None,
    longitude: Optional[float] = None,
    altitude_m: Optional[float] = None,
    battery_percent: Optional[float] = None,
    status: Optional[str] = None,
    raw_payload: Optional[dict] = None,
) -> int:
    with get_connection() as conn:
        cur = conn.execute(
            """INSERT INTO telemetry
               (mission_id, received_at, latitude, longitude, altitude_m, battery_percent, status, raw_json)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (mission_id, _now_iso(), latitude, longitude, altitude_m, battery_percent,
             status, json.dumps(raw_payload) if raw_payload else None),
        )
        return cur.lastrowid


def list_telemetry_for_mission(mission_id: int) -> List[Dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM telemetry WHERE mission_id = ? ORDER BY id ASC", (mission_id,)
        ).fetchall()
        return [dict(r) for r in rows]
