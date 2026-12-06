#!/bin/bash
# One-time setup for the Raspberry Pi 5 (Raspberry Pi OS Bookworm, 64-bit).
# Run from anywhere:   bash deploy/setup_pi.sh
# Safe to re-run.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUN_USER="$(id -un)"
echo "== Wildlife drone setup | repo=$REPO | user=$RUN_USER =="

echo "-- 1/5 System packages (camera library must come from apt)"
sudo apt-get update
sudo apt-get install -y python3-venv python3-pip python3-picamera2 python3-libcamera libcamera-apps rsync

echo "-- 2/5 Python environment (venv can see the apt camera library)"
if [ ! -d "$REPO/venv" ]; then
    python3 -m venv --system-site-packages "$REPO/venv"
fi
source "$REPO/venv/bin/activate"
pip install --upgrade pip
echo "   Installing packages (ultralytics pulls in PyTorch; this takes several minutes)..."
pip install -r "$REPO/deploy/requirements-pi.txt"

echo "-- 3/5 Checking model weights"
MISSING=0
for f in canada_goose_yolov8n.pt deer_yolov8n.pt; do
    if [ -f "$REPO/ai_detection_layer/Weights/$f" ]; then echo "   found: $f"; else echo "   MISSING: Weights/$f"; MISSING=1; fi
done
[ "$MISSING" -eq 1 ] && { echo "Copy the missing weights into ai_detection_layer/Weights/ and re-run."; exit 1; }

echo "-- 4/5 Checking cameras"
if rpicam-hello --list-cameras 2>&1 | grep -q "Available cameras"; then
    rpicam-hello --list-cameras 2>&1 | grep -E "^[0-9]+ :" || true
else
    echo "   WARNING: no cameras reported. Power off, re-seat the ribbon cables, and try again."
fi

echo "-- 5/5 Installing services (start on boot)"
for name in wildlife-controller wildlife-detector; do
    sed -e "s|@USER@|$RUN_USER|g" -e "s|@REPO@|$REPO|g" \
        "$REPO/deploy/$name.service.template" | sudo tee "/etc/systemd/system/$name.service" > /dev/null
done
sudo systemctl daemon-reload
sudo systemctl enable wildlife-controller wildlife-detector
sudo systemctl restart wildlife-controller
sleep 3
sudo systemctl restart wildlife-detector

echo
echo "Done. Check status:"
echo "  systemctl status wildlife-controller wildlife-detector"
echo "  journalctl -u wildlife-detector -f        # live detector log"
echo "  curl http://localhost:8000/health         # should print {\"status\":\"ok\"}"
