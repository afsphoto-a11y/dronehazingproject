# AI Detection Layer

Standalone, runnable implementation of Layer 2 (AI Detection) from your
wildlife monitoring / drone architecture. It also mocks Layer 1 (camera)
so you can develop and test without any hardware.

```
mock_camera.py --> detector.py --> event_emitter.py
   (Layer 1 stand-in)  (Layer 2)     (produces Layer 3's input contract)
```

## Files

| File | Purpose |
|---|---|
| `config.py` | All tunable settings (paths, thresholds, model backend, etc). Edit this first. |
| `mock_camera.py` | Simulates a camera trap. Generates a synthetic field background and randomly draws a dark blob to represent an animal. Has the same `capture_frame()` interface a real camera wrapper should have. |
| `detector.py` | `YOLODetector` (real, uses ultralytics YOLOv8) and `StubDetector` (zero-dependency heuristic, used automatically if `ultralytics` isn't installed — this is what let us test the whole pipeline offline). |
| `event_emitter.py` | Builds a `DetectionEvent`, saves it to `data/events/*.json`, and optionally POSTs it to the Mission Controller. |
| `main.py` | Orchestrates the loop. This is the only file that touches all three components. |

## Quick start

```bash
pip install numpy pillow          # enough to run with StubDetector
python main.py --frames 20 --interval 0.2   # capture 20 mock frames
python main.py                     # run continuously (Ctrl+C to stop)
```

Detected events land in `data/events/`, raw frames in `data/captured_frames/`.

## Switching to a real YOLOv8 model

```bash
pip install ultralytics
```

Then in `config.py`, either leave `YOLO_MODEL_PATH = "yolov8n.pt"` (auto-downloads
on first run if you have internet) or point it at your own fine-tuned `.pt` file.
`main.py` needs no changes — `build_detector()` automatically picks `YOLODetector`
once ultralytics is importable.

Note: stock YOLOv8 only recognizes the COCO classes listed in
`config.TARGET_CLASSES` (bird, cat, dog, horse, sheep, cow, elephant, bear,
zebra, giraffe). For your actual target species you'll likely want to
fine-tune YOLOv8 on your own labeled images, or use MegaDetector instead
(see below).

## Switching to MegaDetector

MegaDetector (via the `PyTorchWildlife` package) is generally a better fit
for camera-trap wildlife detection since it's trained specifically to find
animals (as a single class) rather than classify species. To add it:

1. `pip install PytorchWildlife`
2. Write a `MegaDetectorDetector(BaseDetector)` class in `detector.py` that
   wraps its inference call and returns a `list[Detection]` — same shape
   `YOLODetector` returns.
3. Set `config.MODEL_BACKEND = "megadetector"` and add a branch for it in
   `build_detector()`.

Nothing else in the pipeline (`main.py`, `event_emitter.py`) needs to change,
since they only depend on the `Detection` dataclass shape.

## Switching from MockCamera to a real camera

Write a `RealCamera` class with a `capture_frame()` method returning the
same `Frame` dataclass (image as a numpy array, ISO timestamp, saved frame
path). Swap it in for `MockCamera` in `main.py`. Everything downstream is
unaffected.

## Wiring up the Mission Controller (Layer 3)

Set in `config.py`:

```python
SEND_TO_MISSION_CONTROLLER = True
MISSION_CONTROLLER_URL = "http://<your-pi-ip>:8000/api/detections"
```

`event_emitter.py` will then POST every `DetectionEvent` as JSON to that
endpoint (see `data/events/event_000001.json` for the exact shape) in
addition to saving it locally, once you've built the FastAPI service.
Requires `pip install requests`.

## Known limitations of the mock camera / stub detector

- `StubDetector` is a rough brightness/contrast heuristic meant only for
  offline pipeline testing — it has no real species awareness. Swap to
  `YOLODetector` or MegaDetector before drawing any real conclusions.
- `MockCamera`'s "animal" is just a solid ellipse. It exists purely to
  produce a plausible detect/no-detect signal for testing the plumbing,
  not to evaluate model accuracy.
