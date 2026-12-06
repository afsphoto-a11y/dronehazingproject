"""
mock_camera.py
---------------
Simulates the "Wildlife Monitoring Layer" (fixed camera / camera trap) so
you can develop and test the rest of the pipeline before real hardware is
available.

Design goal: this class exposes the SAME interface a real camera wrapper
would (a `capture_frame()` method returning a numpy image array + metadata),
so main.py never needs to know whether it's talking to a mock or a real
camera. When your IP camera / camera trap arrives, write a `RealCamera`
class with the same method signature and swap it in `main.py`.
"""

import random
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

import config


@dataclass
class Frame:
    image: np.ndarray        # HxWx3 uint8 array, RGB
    timestamp: str            # ISO-8601 UTC
    frame_path: Path          # where the raw frame was saved to disk


class MockCamera:
    """
    Generates synthetic frames. Most frames are "empty field" noise.
    Occasionally (controlled by `animal_probability`) a simple shape is
    drawn to simulate an animal entering the frame, so the detector has
    something plausible to react to during testing.
    """

    def __init__(
        self,
        width: int = config.FRAME_WIDTH,
        height: int = config.FRAME_HEIGHT,
        animal_probability: float = 0.35,
    ):
        self.width = width
        self.height = height
        self.animal_probability = animal_probability
        self._frame_count = 0

    def _generate_background(self) -> Image.Image:
        # Simple mottled green/brown "field" background. Kept bright and
        # low-variance so it doesn't randomly cross the StubDetector's
        # darkness threshold -- only the drawn "animal" blob should do that.
        base = np.random.randint(140, 200, (self.height, self.width, 3), dtype=np.uint8)
        base[:, :, 1] = np.clip(base[:, :, 1] + 20, 0, 255)  # push toward green
        return Image.fromarray(base, mode="RGB")

    def _maybe_draw_animal(self, img: Image.Image) -> bool:
        """Randomly draws a silhouette to simulate an animal. Returns True if drawn."""
        if random.random() > self.animal_probability:
            return False

        draw = ImageDraw.Draw(img)
        cx = random.randint(self.width // 4, 3 * self.width // 4)
        cy = random.randint(self.height // 4, 3 * self.height // 4)
        w = random.randint(60, 160)
        h = random.randint(40, 100)
        color = (random.randint(10, 50), random.randint(10, 40), random.randint(10, 40))
        draw.ellipse([cx - w // 2, cy - h // 2, cx + w // 2, cy + h // 2], fill=color)
        return True

    def capture_frame(self) -> Frame:
        """Captures (generates) a single frame and saves it to disk."""
        img = self._generate_background()
        self._maybe_draw_animal(img)

        self._frame_count += 1
        timestamp = datetime.now(timezone.utc).isoformat()
        filename = f"frame_{self._frame_count:06d}.jpg"
        frame_path = config.CAPTURED_FRAMES_DIR / filename
        img.save(frame_path, format="JPEG", quality=85)

        return Frame(image=np.array(img), timestamp=timestamp, frame_path=frame_path)

    def stream(self, interval_seconds: float = config.CAPTURE_INTERVAL_SECONDS):
        """Generator that yields a new Frame every `interval_seconds`."""
        while True:
            yield self.capture_frame()
            time.sleep(interval_seconds)
