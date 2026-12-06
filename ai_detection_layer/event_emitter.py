"""
event_emitter.py
-----------------
Takes validated detections and turns them into a DetectionEvent -- the
data contract between the AI Detection Layer (Layer 2) and the Mission
Controller (Layer 3).

Keeping this contract explicit and version-stable here means the FastAPI
service you build next just needs to accept this JSON shape on its
`/api/detections` endpoint.
"""

import json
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

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2)


class EventEmitter:
    def __init__(self, events_dir: Path = config.EVENTS_DIR):
        self.events_dir = events_dir
        self._event_count = 0

    def build_event(self, timestamp: str, frame_path: Path, detections: List[Detection]) -> DetectionEvent:
        # Cast to native Python float/bool -- numpy scalar types (float64,
        # bool_) are not JSON-serializable and silently sneak in via the
        # detector's numpy-based confidence math.
        max_conf = float(max((d.confidence for d in detections), default=0.0))
        return DetectionEvent(
            timestamp=timestamp,
            frame_path=str(frame_path),
            detections=[asdict(d) for d in detections],
            max_confidence=round(max_conf, 3),
            triggered_mission=bool(max_conf >= config.CONFIDENCE_THRESHOLD),
        )

    def emit(self, event: DetectionEvent) -> Path:
        """Persists the event locally and (optionally) forwards it to the
        Mission Controller. Local persistence always happens first so no
        detection is ever lost if the Mission Controller is unreachable."""
        self._event_count += 1
        event_path = self.events_dir / f"event_{self._event_count:06d}.json"
        event_path.write_text(event.to_json())

        print(f"[event_emitter] {event.timestamp} | "
              f"animals detected: {len(event.detections)} | "
              f"max_confidence: {event.max_confidence} | saved -> {event_path.name}")

        if config.SEND_TO_MISSION_CONTROLLER:
            self._send_to_mission_controller(event)

        return event_path

    def _send_to_mission_controller(self, event: DetectionEvent) -> Optional[dict]:
        try:
            import requests
        except ImportError:
            print("[event_emitter] `requests` not installed; skipping Mission Controller POST. "
                  "Run `pip install requests` to enable this.")
            return None

        try:
            response = requests.post(
                config.MISSION_CONTROLLER_URL,
                data=event.to_json(),
                headers={"Content-Type": "application/json"},
                timeout=5,
            )
            response.raise_for_status()
            print(f"[event_emitter] forwarded to Mission Controller -> {response.status_code}")
            return response.json()
        except Exception as exc:
            print(f"[event_emitter] failed to reach Mission Controller: {exc}")
            return None
