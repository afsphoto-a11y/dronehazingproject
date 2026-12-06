"""
detector.py
------------
Wraps the AI object detection model (Layer 2). Exposes one method,
`detect(frame)`, that every backend must implement so main.py stays
backend-agnostic.

Two backends are provided:

1. YOLODetector   -- real detector using ultralytics YOLOv8. Requires
                     `pip install ultralytics` and either internet access
                     (to auto-download e.g. "yolov8n.pt") or a local
                     weights file.

2. StubDetector   -- a lightweight heuristic detector with NO external
                     dependencies. It looks for a dark blob against the
                     mocked "field" background, which is exactly what
                     MockCamera draws to simulate an animal. This lets you
                     develop and test the full pipeline (camera -> detector
                     -> mission controller) on a machine with no internet
                     access and no model weights, then swap in YOLODetector
                     or MegaDetector later with zero changes to main.py.

To use MegaDetector instead of YOLOv8: MegaDetector (via the
PyTorchWildlife package) returns bounding boxes + a binary "animal" class
rather than species labels. Write a `MegaDetectorDetector` class here with
the same `detect(frame) -> list[Detection]` signature, point config.py's
MODEL_BACKEND at it, and nothing else in the pipeline needs to change.
"""

from dataclasses import dataclass
from typing import List

import numpy as np

import config


@dataclass
class Detection:
    label: str
    confidence: float
    bbox: tuple  # (x1, y1, x2, y2) in pixel coordinates


class BaseDetector:
    def detect(self, frame_image: np.ndarray) -> List[Detection]:
        raise NotImplementedError


class StubDetector(BaseDetector):
    """No-dependency heuristic detector for offline development/testing."""

    def __init__(self, darkness_threshold: int = 90, min_blob_pixels: int = 800):
        self.darkness_threshold = darkness_threshold
        self.min_blob_pixels = min_blob_pixels

    def detect(self, frame_image: np.ndarray) -> List[Detection]:
        gray = frame_image.mean(axis=2)
        mask = gray < self.darkness_threshold

        if mask.sum() < self.min_blob_pixels:
            return []

        ys, xs = np.where(mask)
        x1, x2 = int(xs.min()), int(xs.max())
        y1, y2 = int(ys.min()), int(ys.max())

        # Fake but plausible confidence score based on blob size, capped at 0.97.
        # The *10 scale factor is calibrated against MockCamera's typical blob
        # sizes so a genuine drawn "animal" clears config.CONFIDENCE_THRESHOLD.
        # Cast to native float -- numpy scalar types are not JSON-serializable.
        blob_ratio = mask.sum() / (frame_image.shape[0] * frame_image.shape[1])
        confidence = float(min(0.97, 0.5 + blob_ratio * 10))

        return [Detection(label="animal", confidence=round(confidence, 3), bbox=(x1, y1, x2, y2))]


class YOLODetector(BaseDetector):
    """Real detector backed by ultralytics YOLOv8."""

    def __init__(self, model_path: str = config.YOLO_MODEL_PATH):
        try:
            from ultralytics import YOLO
        except ImportError as exc:
            raise ImportError(
                "ultralytics is not installed. Run `pip install ultralytics`, "
                "or use StubDetector for offline development."
            ) from exc

        self.model = YOLO(model_path)

    def detect(self, frame_image: np.ndarray) -> List[Detection]:
        results = self.model.predict(source=frame_image, verbose=False)[0]
        detections = []

        for box in results.boxes:
            cls_id = int(box.cls.item())
            label = self.model.names[cls_id]
            confidence = float(box.conf.item())
            x1, y1, x2, y2 = [float(v) for v in box.xyxy[0].tolist()]
            detections.append(Detection(label=label, confidence=confidence, bbox=(x1, y1, x2, y2)))

        return detections


def build_detector() -> BaseDetector:
    """
    Factory that picks a backend based on config.py, falling back to
    StubDetector if the requested backend's dependencies aren't available.
    This keeps `python main.py` runnable out of the box on any machine.
    """
    if config.MODEL_BACKEND == "yolo":
        try:
            return YOLODetector()
        except ImportError as exc:
            print(f"[detector] Falling back to StubDetector: {exc}")
            return StubDetector()

    raise ValueError(f"Unknown MODEL_BACKEND: {config.MODEL_BACKEND}")


def filter_detections(detections: List[Detection]) -> List[Detection]:
    target_normalized = {t.lower().strip() for t in config.TARGET_CLASSES}
    filtered = []
    for d in detections:
        if d.confidence < config.CONFIDENCE_THRESHOLD:
            continue
        if d.label != "animal" and d.label.lower().strip() not in target_normalized:
            continue
        filtered.append(d)
    return filtered
