"""
mock_camera.py
---------------
Simulates a camera so the rest of the pipeline can be tested on a laptop
with no hardware (set WILDLIFE_CAMERA=mock). Same interface as PiCamera:
capture_frame() -> Frame (BGR image).

Note the mock draws plain dark ellipses. It only exists to exercise the
plumbing; the real models may or may not react to it. To test the models
on real wildlife photos use test_images.py, or WILDLIFE_CAMERA=folder.
"""

import random

import numpy as np

import config
from camera_base import Frame, utc_now_iso


class MockCamera:
    def __init__(self, camera_id: str = "cam0", width: int = 640, height: int = 480,
                 animal_probability: float = 0.35):
        self.camera_id = camera_id
        self.width = width
        self.height = height
        self.animal_probability = animal_probability

    def capture_frame(self) -> Frame:
        img = np.random.randint(140, 200, (self.height, self.width, 3), dtype=np.uint8)
        img[:, :, 1] = np.clip(img[:, :, 1] + 20, 0, 255)

        if random.random() <= self.animal_probability:
            cx = random.randint(self.width // 4, 3 * self.width // 4)
            cy = random.randint(self.height // 4, 3 * self.height // 4)
            w = random.randint(60, 160)
            h = random.randint(40, 100)
            yy, xx = np.ogrid[:self.height, :self.width]
            mask = ((xx - cx) / (w / 2)) ** 2 + ((yy - cy) / (h / 2)) ** 2 <= 1
            img[mask] = (random.randint(10, 40), random.randint(10, 40), random.randint(10, 50))

        return Frame(image=img, timestamp=utc_now_iso(), camera_id=self.camera_id)

    def close(self):
        pass


class FolderCamera:
    """
    Replays still images from a folder as if they were live camera frames
    (set WILDLIFE_CAMERA=folder and WILDLIFE_FOLDER=/path/to/images). Lets
    you test the whole pipeline -- real models, events, Mission Controller --
    with real wildlife photos, before or without the physical cameras.
    """

    def __init__(self, folder, camera_id: str = "cam0"):
        from pathlib import Path
        self.camera_id = camera_id
        self.files = sorted(p for p in Path(folder).iterdir()
                            if p.suffix.lower() in (".jpg", ".jpeg", ".png"))
        if not self.files:
            raise RuntimeError(f"No images found in {folder}")
        self._i = 0

    def capture_frame(self) -> Frame:
        import cv2
        path = self.files[self._i % len(self.files)]
        self._i += 1
        img = cv2.imread(str(path))  # BGR
        return Frame(image=img, timestamp=utc_now_iso(), camera_id=self.camera_id)

    def close(self):
        pass
