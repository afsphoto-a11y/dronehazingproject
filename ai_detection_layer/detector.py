"""
detector.py
------------
Wraps the AI object detection models (Layer 2). Exposes one method,
`detect(frame)`, that every backend implements so main.py stays
backend-agnostic.

Image convention: frames are numpy arrays in **BGR** channel order (the
OpenCV / ultralytics convention). Camera classes are responsible for
delivering BGR.

Backends:

1. MultiYOLODetector -- the real detector. Loads every model listed in
   config.MODEL_PATHS (one for Canada geese, one for deer) and runs each
   on every frame, merging the results.

2. StubDetector -- a fake dark-blob heuristic used ONLY to test the
   plumbing on a machine with no weights. It is never used in the field
   unless config.ALLOW_STUB_FALLBACK is turned on.
"""

from dataclasses import dataclass
from typing import List

import cv2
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

        blob_ratio = mask.sum() / (frame_image.shape[0] * frame_image.shape[1])
        confidence = float(min(0.97, 0.5 + blob_ratio * 10))

        return [Detection(label="animal", confidence=round(confidence, 3), bbox=(x1, y1, x2, y2))]


def _iou(a, b) -> float:
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def suppress_cross_model_overlaps(detections: List[Detection], iou_threshold: float) -> List[Detection]:
    """
    The goose and deer models are separate, so each can fire on the other
    species. When two boxes with DIFFERENT labels cover the same animal
    (IoU above the threshold), keep only the more confident one.
    """
    kept: List[Detection] = []
    for d in sorted(detections, key=lambda x: x.confidence, reverse=True):
        if any(k.label != d.label and _iou(k.bbox, d.bbox) >= iou_threshold for k in kept):
            continue
        kept.append(d)
    return kept


class MultiYOLODetector(BaseDetector):
    """Runs several ultralytics YOLO models on each frame and merges the detections."""

    def __init__(self, model_paths=None, imgsz: int = None, conf: float = None):
        try:
            from ultralytics import YOLO
        except ImportError as exc:
            raise ImportError(
                "ultralytics is not installed. Run setup.sh (or `pip install ultralytics`)."
            ) from exc

        model_paths = list(model_paths if model_paths is not None else config.MODEL_PATHS)
        missing = [str(p) for p in model_paths if not p.exists()]
        if missing:
            raise FileNotFoundError(
                "Model weight file(s) not found: " + ", ".join(missing)
                + " -- check config.MODEL_PATHS / the Weights folder (names are case-sensitive on Linux)."
            )

        self.imgsz = imgsz or config.MODEL_IMGSZ
        # Ask the model for anything at/above our threshold; no point in
        # decoding boxes we're going to throw away.
        self.conf = conf if conf is not None else config.CONFIDENCE_THRESHOLD
        self.models = []
        for p in model_paths:
            model = YOLO(str(p))
            self.models.append((p.name, model))
            print(f"[detector] loaded {p.name} | classes={list(model.names.values())}", flush=True)

        # Warm-up: the first inference is slow (memory allocation, graph setup).
        # Pay that cost at startup instead of on the first real animal.
        blank = np.zeros((self.imgsz, self.imgsz, 3), dtype=np.uint8)
        for _name, model in self.models:
            model.predict(source=blank, imgsz=self.imgsz, verbose=False)

    def detect(self, frame_image: np.ndarray) -> List[Detection]:
        # Downscale ONCE to model size (the camera frame is 1640x1232) instead
        # of letting each model resize the full frame itself, then map boxes
        # back to full-frame pixels.
        h, w = frame_image.shape[:2]
        scale = min(1.0, self.imgsz / max(h, w))
        small = (cv2.resize(frame_image, (round(w * scale), round(h * scale)),
                            interpolation=cv2.INTER_LINEAR) if scale < 1.0 else frame_image)

        detections: List[Detection] = []
        for _name, model in self.models:
            result = model.predict(source=small, imgsz=self.imgsz, conf=self.conf, verbose=False)[0]
            if len(result.boxes) == 0:
                continue
            xyxy = result.boxes.xyxy.cpu().numpy() / scale
            confs = result.boxes.conf.cpu().numpy()
            clss = result.boxes.cls.cpu().numpy().astype(int)
            for (x1, y1, x2, y2), conf, cls_id in zip(xyxy, confs, clss):
                detections.append(Detection(
                    label=model.names[int(cls_id)],
                    confidence=round(float(conf), 3),
                    bbox=(float(x1), float(y1), float(x2), float(y2)),
                ))
        return suppress_cross_model_overlaps(detections, config.CROSS_MODEL_IOU)


def build_detector() -> BaseDetector:
    """
    Builds the real detector. If it can't be built (weights missing,
    ultralytics not installed) this raises a clear error -- unless
    config.ALLOW_STUB_FALLBACK is True, in which case the fake detector is
    used (testing only).
    """
    if config.MODEL_BACKEND != "yolo":
        raise ValueError(f"Unknown MODEL_BACKEND: {config.MODEL_BACKEND}")

    try:
        return MultiYOLODetector()
    except (ImportError, FileNotFoundError) as exc:
        if config.ALLOW_STUB_FALLBACK:
            print(f"[detector] WARNING: using StubDetector (testing only): {exc}", flush=True)
            return StubDetector()
        raise


def _normalize(label: str) -> str:
    return label.lower().replace("_", " ").replace("-", " ").strip()


def filter_detections(detections: List[Detection]) -> List[Detection]:
    target_normalized = {_normalize(t) for t in config.TARGET_CLASSES}
    filtered = []
    for d in detections:
        if d.confidence < config.CONFIDENCE_THRESHOLD:
            continue
        # "animal" is the StubDetector's generic label (testing only).
        if d.label != "animal" and _normalize(d.label) not in target_normalized:
            continue
        filtered.append(d)
    return filtered
