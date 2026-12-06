"""
pi_camera.py
-------------
Real camera wrapper for Raspberry Pi CSI cameras (Camera Module 2 NoIR on a
Pi 5, which has two camera ports). Uses Picamera2, which is installed from
apt on Raspberry Pi OS (NOT pip) -- setup.sh handles this.

Same interface as MockCamera: capture_frame() -> Frame.
"""

import config
from camera_base import Frame, utc_now_iso


class PiCamera:
    def __init__(self, camera_num: int = 0):
        # Imported here so the rest of the project runs on a laptop that
        # doesn't have picamera2.
        from picamera2 import Picamera2

        self.camera_num = camera_num
        self.camera_id = f"cam{camera_num}"

        tuning = None
        if config.USE_NOIR_TUNING:
            try:
                tuning = Picamera2.load_tuning_file("imx219_noir.json")
            except Exception as exc:  # noqa: BLE001
                print(f"[camera] {self.camera_id}: NoIR tuning file not loaded ({exc}); "
                      f"using default tuning", flush=True)

        self.picam = Picamera2(camera_num, tuning=tuning) if tuning else Picamera2(camera_num)

        size = (config.FRAME_WIDTH, config.FRAME_HEIGHT)
        # Picamera2's "RGB888" format is stored B,G,R in memory, which is
        # exactly the BGR order ultralytics/OpenCV want. No conversion needed.
        cam_config = self.picam.create_still_configuration(
            main={"size": size, "format": "RGB888"},
            buffer_count=2,
        )
        self.picam.configure(cam_config)
        self.picam.start()
        print(f"[camera] {self.camera_id} started at {size[0]}x{size[1]}", flush=True)

    def capture_frame(self) -> Frame:
        image = self.picam.capture_array("main")
        # Some modes return 4 channels (XBGR); keep the first 3.
        if image.ndim == 3 and image.shape[2] == 4:
            image = image[:, :, :3]
        return Frame(image=image, timestamp=utc_now_iso(), camera_id=self.camera_id)

    def close(self):
        try:
            self.picam.stop()
            self.picam.close()
        except Exception:  # noqa: BLE001
            pass
