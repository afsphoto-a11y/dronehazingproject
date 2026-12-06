#!/bin/bash
# One-time setup for the AI Detection Layer on the Raspberry Pi.
# Run this once from inside the ai_detection_layer folder:
#   bash setup.sh
set -e

echo "== Wildlife AI Detection Layer setup =="

# 1. Create an isolated Python environment so these packages don't clash
#    with anything else installed system-wide on the Pi.
if [ ! -d "venv" ]; then
    echo "Creating virtual environment..."
    python3 -m venv venv
else
    echo "Virtual environment already exists, skipping creation."
fi

# 2. Activate it and install dependencies.
source venv/bin/activate
echo "Installing dependencies (this can take several minutes on a Pi)..."
pip install --upgrade pip
pip install -r requirements.txt

# 3. Confirm the two model weight files are actually present.
echo
echo "Checking model weights..."
MISSING=0
for f in "Weights/deer_yolov8n.pt" "Weights/canada_goose_yolov8n.pt"; do
    if [ -f "$f" ]; then
        echo "  found: $f"
    else
        echo "  MISSING: $f"
        MISSING=1
    fi
done

if [ "$MISSING" -eq 1 ]; then
    echo
    echo "WARNING: one or more weight files are missing from Weights/."
    echo "Copy them in before running main.py, or detection will fail to start."
fi

echo
echo "Setup complete. To run the detector by hand:"
echo "  source venv/bin/activate"
echo "  python3 main.py --frames 5"
