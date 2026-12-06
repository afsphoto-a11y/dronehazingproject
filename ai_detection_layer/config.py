"""
config.py
---------
Central configuration for the AI Detection Layer.

Keeping every tunable value in one place makes it trivial to move from
"mock camera on a laptop" to "real camera trap in the field" later --
you should only ever need to edit this file, not the pipeline logic.
"""

from pathlib import Path

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
CAPTURED_FRAMES_DIR = DATA_DIR / "captured_frames"   # raw frames from the camera
EVENTS_DIR = DATA_DIR / "events"                     # JSON detection events
LOG_FILE = DATA_DIR / "detection_layer.log"

for d in (DATA_DIR, CAPTURED_FRAMES_DIR, EVENTS_DIR):
    d.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# Camera / capture settings
# ---------------------------------------------------------------------------
CAPTURE_INTERVAL_SECONDS = 3.0     # how often we grab a frame
FRAME_WIDTH = 640
FRAME_HEIGHT = 480

# ---------------------------------------------------------------------------
# Model settings
# ---------------------------------------------------------------------------
# "yolo" uses ultralytics YOLOv8 (pip install ultralytics).
# "megadetector" is left as a stub -- MegaDetector (PyTorchWildlife) uses a
# different API; see detector.py for notes on swapping it in.
MODEL_BACKEND = "yolo"

# Any local weights path or an ultralytics model name (auto-downloads with
# internet access, e.g. "yolov8n.pt"). Point this at a local .pt file if you
# don't have internet access on the field device.
YOLO_MODEL_PATH = "weights/deer_goose_yolov8.pt"

# COCO class names YOLOv8n already knows that are relevant to wildlife work.
# Swap/extend this list once you fine-tune on your own species, or drop the
# filter entirely if you're using a wildlife-specific model like MegaDetector.
TARGET_CLASSES = {
    "White-tailed deer", "Canada Goose",
}

# Detections below this confidence are discarded before they ever reach the
# Mission Controller -- this is your first line of false-positive defense.
CONFIDENCE_THRESHOLD = 0.55

# ---------------------------------------------------------------------------
# Mission Controller integration (Layer 3) -- not required to run this layer
# standalone, but the emitter will use it once you're ready to wire things up.
# ---------------------------------------------------------------------------
MISSION_CONTROLLER_URL = "http://localhost:8000/api/detections"
SEND_TO_MISSION_CONTROLLER = False   # flip to True once that service exists
