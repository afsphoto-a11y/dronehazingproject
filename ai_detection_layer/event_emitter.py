"""
event_emitter.py
-----------------
Turns validated detections into a DetectionEvent -- the data contract
between the AI Detection Layer (Layer 2) and the Mission Controller
(Layer 3) -- saves it locally, and forwards it to the Mission Controller.

Local saving always happens first, so no detection is lost if the
controller is down.
"""

import json
import re
import time
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import List, Optional

import config
from detector import Detection


@dataclass
class DetectionEvent:
    timestamp: str
    frame_path: str
    detections: List[dict]
    max_confidence: float
    triggered_mission: bool = field(default=False)
    camera_id: str = "cam0"
    species_counts: dict = field(default_factory=dict)
    camera_lat: Optional[float] = None
    camera_lon: Optional[float] = None

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2)


class EventEmitter:
    def __init__(self, events_dir: Path = config.EVENTS_DIR):
        self.events_dir = events_dir
        self._last_mission_request = None   # time.monotonic() of last mission-triggering event

    def build_event(self, timestamp: str, frame_path: Path, detections: List[Detection],
                    camera_id: str = "cam0") -> DetectionEvent:
        # Native Python types only -- numpy scalars are not JSON-serializable.
        max_conf = float(max((d.confidence for d in detections), default=0.0))
        return DetectionEvent(
            timestamp=timestamp,
            frame_path=str(frame_path),
            detections=[asdict(d) for d in detections],
            max_confidence=round(max_conf, 3),
            triggered_mission=self._should_request_mission(max_conf),
            camera_id=camera_id,
            species_counts=dict(Counter(d.label for d in detections)),
            camera_lat=config.CAMERA_LAT,
            camera_lon=config.CAMERA_LON,
        )

    def _should_request_mission(self, max_conf: float) -> bool:
        """True only if confident enough AND the mission cooldown has elapsed."""
        if max_conf < config.CONFIDENCE_THRESHOLD:
            return False
        now = time.monotonic()
        if (self._last_mission_request is not None
                and now - self._last_mission_request < config.MISSION_COOLDOWN_SECONDS):
            return False
        self._last_mission_request = now
        return True

    def emit(self, event: DetectionEvent) -> Path:
        """Persists the event locally and (optionally) forwards it."""
        stamp = re.sub(r"[^0-9T]", "", event.timestamp.split("+")[0])  # keeps microseconds: unique per event
        event_path = self.events_dir / f"event_{stamp}_{event.camera_id}.json"
        event_path.write_text(event.to_json())

        print(f"[event] {event.timestamp} | {event.camera_id} | {event.species_counts} | "
              f"max_conf={event.max_confidence} | mission_requested={event.triggered_mission} | "
              f"saved {event_path.name}", flush=True)

        if config.SEND_TO_MISSION_CONTROLLER:
            self._send_to_mission_controller(event)

        return event_path

    def _send_to_mission_controller(self, event: DetectionEvent) -> Optional[dict]:
        try:
            import requests
        except ImportError:
            print("[event] `requests` not installed; skipping Mission Controller POST.", flush=True)
            return None

        try:
            response = requests.post(
                config.MISSION_CONTROLLER_URL,
                data=event.to_json(),
                headers={"Content-Type": "application/json"},
                timeout=5,
            )
            response.raise_for_status()
            body = response.json()
            print(f"[event] sent to Mission Controller -> detection_id={body.get('detection_id')} "
                  f"mission_created={body.get('mission_created')}", flush=True)
            return body
        except Exception as exc:  # noqa: BLE001
            print(f"[event] could not reach Mission Controller (event is saved locally): {exc}", flush=True)
            return None
