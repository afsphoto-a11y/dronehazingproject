"""
frame_store.py
---------------
Saving frames to disk (raw + optional annotated copy) and keeping the
captured-frames folder under a size cap by deleting the oldest files.
"""

import re
import shutil
from pathlib import Path
from typing import List

import cv2

import config
from camera_base import Frame
from detector import Detection

_COLORS = {"canada goose": (0, 165, 255), "deer": (0, 200, 0)}  # BGR


def _safe_ts(timestamp: str) -> str:
    # 2026-12-06T18:30:01.123456+00:00 -> 20261206T183001123456 (microseconds keep names unique)
    return re.sub(r"[^0-9T]", "", timestamp.split("+")[0])


def save_frame(frame: Frame, detections: List[Detection] = None, tag: str = "det") -> Path:
    """Saves the raw frame (and an annotated copy if configured). Returns the raw path."""
    stem = f"{_safe_ts(frame.timestamp)}_{frame.camera_id}_{tag}"
    raw_path = config.CAPTURED_FRAMES_DIR / f"{stem}.jpg"
    cv2.imwrite(str(raw_path), frame.image, [cv2.IMWRITE_JPEG_QUALITY, 90])
    frame.frame_path = raw_path

    if detections and config.SAVE_ANNOTATED_FRAMES:
        img = frame.image.copy()
        thickness = max(2, img.shape[1] // 400)
        for d in detections:
            x1, y1, x2, y2 = [int(v) for v in d.bbox]
            color = _COLORS.get(d.label.lower().replace("_", " "), (0, 0, 255))
            cv2.rectangle(img, (x1, y1), (x2, y2), color, thickness)
            cv2.putText(img, f"{d.label} {d.confidence:.2f}", (x1, max(20, y1 - 8)),
                        cv2.FONT_HERSHEY_SIMPLEX, max(0.6, img.shape[1] / 1600), color, thickness)
        cv2.imwrite(str(config.CAPTURED_FRAMES_DIR / f"{stem}_annotated.jpg"), img,
                    [cv2.IMWRITE_JPEG_QUALITY, 85])

    return raw_path


def disk_has_room() -> bool:
    """False when free space on the data disk is below config.MIN_FREE_GB."""
    return shutil.disk_usage(config.CAPTURED_FRAMES_DIR).free / 1024 ** 3 >= config.MIN_FREE_GB


def prune_frames() -> int:
    """Deletes oldest frames until under MAX_FRAMES_STORAGE_GB (0 = never delete). Returns count deleted."""
    if config.MAX_FRAMES_STORAGE_GB <= 0:
        return 0
    limit = config.MAX_FRAMES_STORAGE_GB * 1024 ** 3
    files = [p for p in config.CAPTURED_FRAMES_DIR.glob("*.jpg")]
    sizes = {p: p.stat().st_size for p in files}
    total = sum(sizes.values())
    deleted = 0
    for p in sorted(files, key=lambda f: f.stat().st_mtime):
        if total <= limit:
            break
        total -= sizes[p]
        p.unlink(missing_ok=True)
        deleted += 1
    return deleted
