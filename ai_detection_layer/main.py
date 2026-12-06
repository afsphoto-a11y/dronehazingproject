"""
main.py
--------
Orchestrates the AI Detection Layer end to end:

    MockCamera  --frame-->  Detector  --detections-->  EventEmitter

Run it directly:

    python main.py                 # runs forever, one capture per CAPTURE_INTERVAL_SECONDS
    python main.py --once           # captures a single frame and exits (useful for quick tests)
    python main.py --frames 10      # captures N frames then exits

This is intentionally the ONLY file that knows about all three components.
Swapping MockCamera for a real camera, or the stub detector for YOLO/
MegaDetector, never requires touching this orchestration logic --
only config.py and the relevant module.
"""

import argparse
import sys

import config
from detector import build_detector, filter_detections
from event_emitter import EventEmitter
from mock_camera import MockCamera


def run(num_frames: int = None, interval_seconds: float = config.CAPTURE_INTERVAL_SECONDS):
    camera = MockCamera()
    detector = build_detector()
    emitter = EventEmitter()

    print(f"[main] Starting detection layer | backend={type(detector).__name__} | "
          f"threshold={config.CONFIDENCE_THRESHOLD} | interval={interval_seconds}s")
    print("[main] Press Ctrl+C to stop.\n")

    frame_stream = camera.stream(interval_seconds=interval_seconds)
    count = 0

    try:
        for frame in frame_stream:
            count += 1
            raw_detections = detector.detect(frame.image)
            valid_detections = filter_detections(raw_detections)

            if valid_detections:
                event = emitter.build_event(frame.timestamp, frame.frame_path, valid_detections)
                emitter.emit(event)
            else:
                print(f"[main] {frame.timestamp} | no qualifying detections (frame {frame.frame_path.name})")

            if num_frames and count >= num_frames:
                break
    except KeyboardInterrupt:
        print("\n[main] Stopped by user.")
        sys.exit(0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="AI Detection Layer runner")
    parser.add_argument("--once", action="store_true", help="Capture a single frame and exit")
    parser.add_argument("--frames", type=int, default=None, help="Capture N frames then exit")
    parser.add_argument("--interval", type=float, default=config.CAPTURE_INTERVAL_SECONDS,
                         help="Seconds between captures")
    args = parser.parse_args()

    n = 1 if args.once else args.frames
    run(num_frames=n, interval_seconds=args.interval)
