"""
test_images.py
---------------
Quick check that both models work: runs them on image files you give it and
prints what they find. Use this on the Pi BEFORE relying on the cameras.

    python test_images.py photo1.jpg photo2.jpg
    python test_images.py ../Training_Canada_Goose/valid/images/*.jpg
"""

import sys

import cv2

from detector import MultiYOLODetector, filter_detections

if len(sys.argv) < 2:
    sys.exit("usage: python test_images.py image1.jpg [image2.jpg ...]")

detector = MultiYOLODetector()
for path in sys.argv[1:]:
    img = cv2.imread(path)  # BGR, same as the cameras deliver
    if img is None:
        print(f"{path}: could not read image")
        continue
    raw = detector.detect(img)
    kept = filter_detections(raw)
    summary = ", ".join(f"{d.label} {d.confidence:.2f}" for d in kept) or "nothing above threshold"
    print(f"{path}: {summary}  (raw={len(raw)})")
