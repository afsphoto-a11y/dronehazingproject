"""
camera_base.py
---------------
The shared Frame type and camera factory. Every camera class (real or mock)
returns Frames with the same shape, so main.py never cares which one it has.

Frame.image is a numpy array, HxWx3, uint8, in BGR channel order (what
OpenCV and ultralytics expect).
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

import numpy as np

import config


@dataclass
class Frame:
    image: np.ndarray          # HxWx3 uint8, BGR
    timestamp: str             # ISO-8601 UTC
    camera_id: str             # e.g. "cam0"
    frame_path: Optional[Path] = None   # set when the frame is saved to disk


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def build_cameras() -> List["object"]:
    """
    Returns a list of ready camera objects based on config.CAMERA_BACKEND.
    For the Pi, a camera that fails to start is skipped with a warning (so
    one loose ribbon cable doesn't take down the other camera). Raises if
    no camera at all could be started.
    """
    if config.CAMERA_BACKEND == "mock":
        from mock_camera import MockCamera
        return [MockCamera(camera_id="cam0"), MockCamera(camera_id="cam1")]

    if config.CAMERA_BACKEND == "folder":
        import os
        from mock_camera import FolderCamera
        return [FolderCamera(os.environ["WILDLIFE_FOLDER"], camera_id="cam0")]

    if config.CAMERA_BACKEND == "picamera2":
        from pi_camera import PiCamera
        cameras = []
        for num in config.CAMERA_NUMBERS:
            try:
                cameras.append(PiCamera(camera_num=num))
            except Exception as exc:  # noqa: BLE001 - report and carry on with other cameras
                print(f"[camera] cam{num} could not be started: {exc}", flush=True)
        if not cameras:
            raise RuntimeError(
                "No Pi cameras could be started. Check the ribbon cables, then run "
                "`rpicam-hello --list-cameras` to see what the Pi detects."
            )
        return cameras

    raise ValueError(f"Unknown CAMERA_BACKEND: {config.CAMERA_BACKEND}")
