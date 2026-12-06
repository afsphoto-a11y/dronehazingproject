"""
main.py
--------
Runs the AI Detection Layer end to end on the Pi:

    cameras (cam0, cam1)  ->  detector (goose + deer models)  ->  events

Run it by hand:

    python main.py                 # run forever (what the systemd service does)
    python main.py --once          # one capture cycle, then exit
    python main.py --frames 10     # 10 capture cycles, then exit
    python main.py --no-send       # don't post to the Mission Controller

Each cycle grabs one frame from every working camera. Frames are saved to
disk only when something is detected (plus optional empty-frame samples).
"""

import argparse
import signal
import sys
import time

import config
from camera_base import build_cameras
from detector import build_detector, filter_detections
from event_emitter import EventEmitter
from frame_store import disk_has_room, prune_frames, save_frame

_running = True


def _stop(*_):
    global _running
    _running = False


def run(num_cycles=None, interval_seconds=config.CAPTURE_INTERVAL_SECONDS):
    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    cameras = build_cameras()
    detector = build_detector()
    emitter = EventEmitter()

    print(f"[main] Started | cameras={[c.camera_id for c in cameras]} | "
          f"detector={type(detector).__name__} | conf>={config.CONFIDENCE_THRESHOLD} | "
          f"interval={interval_seconds}s | send_to_controller={config.SEND_TO_MISSION_CONTROLLER}",
          flush=True)

    last_event_time = {}       # camera_id -> time.monotonic() of last logged event
    cycles = frames = events = saves_since_prune = empty_counter = 0
    last_heartbeat = time.monotonic()

    try:
        while _running:
            cycle_start = time.monotonic()
            cycles += 1

            for cam in cameras:
                try:
                    frame = cam.capture_frame()
                except Exception as exc:  # noqa: BLE001
                    print(f"[main] {cam.camera_id} capture failed: {exc}", flush=True)
                    continue
                frames += 1

                try:
                    valid = filter_detections(detector.detect(frame.image))
                except Exception as exc:  # noqa: BLE001
                    print(f"[main] {cam.camera_id} detection failed: {exc}", flush=True)
                    continue

                if valid:
                    now = time.monotonic()
                    last = last_event_time.get(cam.camera_id)
                    if last is not None and now - last < config.EVENT_COOLDOWN_SECONDS:
                        continue  # same animals still in view; skip duplicate event
                    last_event_time[cam.camera_id] = now

                    if disk_has_room():
                        path = save_frame(frame, valid)
                        saves_since_prune += 1
                    else:
                        path = "not_saved_disk_full"
                        print("[main] WARNING: disk almost full, frame NOT saved. "
                              "Run deploy/offload.sh to free space.", flush=True)
                    event = emitter.build_event(frame.timestamp, path, valid, camera_id=cam.camera_id)
                    emitter.emit(event)
                    events += 1
                elif config.SAVE_EMPTY_FRAME_EVERY_N:
                    empty_counter += 1
                    if empty_counter % config.SAVE_EMPTY_FRAME_EVERY_N == 0 and disk_has_room():
                        save_frame(frame, tag="empty")
                        saves_since_prune += 1

            if saves_since_prune >= 25:
                removed = prune_frames()
                saves_since_prune = 0
                if removed:
                    print(f"[main] storage cap reached, deleted {removed} oldest frames", flush=True)

            if time.monotonic() - last_heartbeat >= 60:
                print(f"[main] alive | cycles={cycles} frames={frames} events={events}", flush=True)
                last_heartbeat = time.monotonic()

            if num_cycles and cycles >= num_cycles:
                break

            # Sleep the remainder of the interval (in small steps so Ctrl+C / stop is quick).
            while _running and time.monotonic() - cycle_start < interval_seconds:
                time.sleep(0.1)
    finally:
        for cam in cameras:
            cam.close()
        print(f"[main] Stopped | cycles={cycles} frames={frames} events={events}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="AI Detection Layer runner")
    parser.add_argument("--once", action="store_true", help="One capture cycle, then exit")
    parser.add_argument("--frames", type=int, default=None, help="Run N capture cycles, then exit")
    parser.add_argument("--interval", type=float, default=config.CAPTURE_INTERVAL_SECONDS,
                        help="Seconds between capture cycles")
    parser.add_argument("--no-send", action="store_true", help="Don't post events to the Mission Controller")
    args = parser.parse_args()

    if args.no_send:
        config.SEND_TO_MISSION_CONTROLLER = False

    run(num_cycles=1 if args.once else args.frames, interval_seconds=args.interval)
