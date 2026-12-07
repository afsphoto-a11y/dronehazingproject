"""
config.py
---------
Central configuration for the AI Detection Layer.

Every value that might change between "laptop with mock camera" and "Pi in
the field" lives here. Most can also be overridden with an environment
variable (set in the systemd service file) so you never have to edit code
on the Pi just to flip a setting.
"""

import os
from pathlib import Path


def _env_bool(name: str, default: bool) -> bool:
    val = os.environ.get(name)
    if val is None:
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


def _env_float(name: str, default: float) -> float:
    val = os.environ.get(name)
    return float(val) if val not in (None, "") else default


def _env_opt_float(name: str):
    val = os.environ.get(name)
    return float(val) if val not in (None, "") else None


# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
# Set WILDLIFE_DATA_DIR to put data on an external SSD / USB drive.
DATA_DIR = Path(os.environ.get("WILDLIFE_DATA_DIR", BASE_DIR / "data"))
CAPTURED_FRAMES_DIR = DATA_DIR / "captured_frames"   # frames saved when something is detected
EVENTS_DIR = DATA_DIR / "events"                     # JSON detection events
LOG_FILE = DATA_DIR / "detection_layer.log"

for d in (DATA_DIR, CAPTURED_FRAMES_DIR, EVENTS_DIR):
    d.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# Camera settings
# ---------------------------------------------------------------------------
# "picamera2" = real Raspberry Pi CSI cameras (on the Pi).
# "mock"      = synthetic frames, for testing on a laptop / no hardware.
CAMERA_BACKEND = os.environ.get("WILDLIFE_CAMERA", "picamera2")

# Which Pi camera ports to use. The Pi 5 has two (CAM0 and CAM1) -> [0, 1].
# If only one camera is plugged in, the system uses just that one.
CAMERA_NUMBERS = [0, 1]

# Capture resolution for the Pi cameras. 1640x1232 is the IMX219's native
# 2x2-binned mode (fast, full field of view). The model downsizes to 640
# internally. For small/distant animals try (3280, 2464) at the cost of speed.
FRAME_WIDTH = 1640
FRAME_HEIGHT = 1232

# Camera Module 2 NoIR has no infrared-cut filter. Using libcamera's NoIR
# tuning file gives much more sensible colors in daylight.
USE_NOIR_TUNING = _env_bool("WILDLIFE_NOIR_TUNING", True)

# Seconds between capture cycles (each cycle grabs one frame per camera).
CAPTURE_INTERVAL_SECONDS = _env_float("WILDLIFE_INTERVAL", 3.0)

# ---------------------------------------------------------------------------
# Model settings
# ---------------------------------------------------------------------------
MODEL_BACKEND = "yolo"

# Two separate single-class models, both run on every frame. Their output
# labels are exactly the class names in each model's data.yaml
# ("Canada_Goose" and "Deer").
WEIGHTS_DIR = BASE_DIR / "Weights"
MODEL_PATHS = [
    WEIGHTS_DIR / "canada_goose_yolov8n.pt",
    WEIGHTS_DIR / "deer_yolov8n.pt",
]

# Input size the models were trained at (see Training_*/train_*.py: imgsz=640).
MODEL_IMGSZ = 640

# The two models can each fire on the other species. If a goose box and a
# deer box overlap by more than this (IoU), only the more confident survives.
CROSS_MODEL_IOU = _env_float("WILDLIFE_CROSS_IOU", 0.5)

# Labels that count as a target. Compared after normalizing case and
# treating "_", "-" and " " as the same, so "Canada_Goose" == "canada goose".
TARGET_CLASSES = {"Canada_Goose", "Deer"}

# Detections below this confidence are discarded before they reach the
# Mission Controller -- your first line of false-positive defense.
CONFIDENCE_THRESHOLD = _env_float("WILDLIFE_CONF", 0.55)

# If the real model can't load (missing weights / ultralytics not installed),
# should we silently use the fake blob detector instead? NO in the field:
# it would "detect" shadows. Only set True for pipeline testing.
ALLOW_STUB_FALLBACK = _env_bool("WILDLIFE_ALLOW_STUB", False)

# ---------------------------------------------------------------------------
# Event handling / storage
# ---------------------------------------------------------------------------
# After logging a detection on a camera, ignore further detections on that
# same camera for this many seconds (stops one flock creating hundreds of
# near-identical events). Lower = more data, higher = less clutter.
EVENT_COOLDOWN_SECONDS = _env_float("WILDLIFE_EVENT_COOLDOWN", 5.0)

# After a detection is allowed to request a drone mission, don't request
# another for this long (the Mission Controller also refuses overlapping
# missions, this just avoids spamming it).
MISSION_COOLDOWN_SECONDS = _env_float("WILDLIFE_MISSION_COOLDOWN", 300.0)

# Also save an extra copy of the frame with boxes drawn on it.
SAVE_ANNOTATED_FRAMES = _env_bool("WILDLIFE_SAVE_ANNOTATED", True)

# Optionally save every Nth *empty* frame too (0 = never). Useful for
# collecting "negative" examples for retraining.
SAVE_EMPTY_FRAME_EVERY_N = int(os.environ.get("WILDLIFE_SAVE_EMPTY_EVERY", "0"))

# 0 (default) = NEVER delete saved frames; keep everything for data
# collection and move it off the Pi with deploy/offload.sh. Set a number
# (GB) only if you want the oldest frames auto-deleted past that size.
MAX_FRAMES_STORAGE_GB = _env_float("WILDLIFE_MAX_GB", 0.0)

# Safety valve: if the disk has less free space than this, stop saving
# images (events are still logged) so the Pi never fills up and crashes.
MIN_FREE_GB = _env_float("WILDLIFE_MIN_FREE_GB", 2.0)

# Where the camera is (optional). If None, the Mission Controller uses its
# saved station position (see mission_controller/home_store.py). NOTE: the controller ignores this for flights.
CAMERA_LAT = _env_opt_float("WILDLIFE_CAMERA_LAT")
CAMERA_LON = _env_opt_float("WILDLIFE_CAMERA_LON")

# ---------------------------------------------------------------------------
# Mission Controller integration (Layer 3). It runs on the same Pi.
# ---------------------------------------------------------------------------
MISSION_CONTROLLER_URL = os.environ.get(
    "WILDLIFE_CONTROLLER_URL", "http://127.0.0.1:8000/api/detections"
)
SEND_TO_MISSION_CONTROLLER = _env_bool("WILDLIFE_SEND", True)
