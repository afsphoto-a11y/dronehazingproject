#!/bin/bash
# Move collected data off the Pi without losing anything.
#
#   bash deploy/offload.sh /media/usb/wildlife                 # to a USB drive / SSD
#   bash deploy/offload.sh user@laptop-or-nas:/data/wildlife   # over the network (needs ssh)
#
# - Frames are MOVED: each file is deleted from the Pi only after rsync has
#   copied it successfully. Files younger than 10 minutes are skipped so a
#   frame that is still being written is never grabbed.
# - Event JSON files and a consistent copy of the mission database are COPIED
#   (they're small; the Pi keeps its own copy).
# Safe to run as often as you like, e.g. nightly (see deploy/README.md).
set -euo pipefail

DEST="${1:-}"
[ -z "$DEST" ] && { echo "usage: bash deploy/offload.sh <destination>"; exit 1; }

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DATA="${WILDLIFE_DATA_DIR:-$REPO/ai_detection_layer/data}"
STAMP="$(date +%Y%m%dT%H%M%S)"

# Local folder destination must exist (protects against an unmounted USB drive
# silently writing into the Pi's own SD card).
if [[ "$DEST" != *:* ]] && [ ! -d "$DEST" ]; then
    echo "Destination $DEST does not exist (is the drive plugged in and mounted?)"; exit 1
fi

echo "== frames (moved after verified copy)"
( cd "$DATA/captured_frames" && find . -type f -name '*.jpg' -mmin +10 -print0 ) \
  | rsync -a --from0 --files-from=- --remove-source-files --info=stats1 \
        "$DATA/captured_frames/" "$DEST/captured_frames/"

echo "== events (copied)"
rsync -a "$DATA/events/" "$DEST/events/"

echo "== mission database (consistent snapshot)"
DB="$REPO/mission_controller/data/mission_controller.db"
if [ -f "$DB" ]; then
    SNAP="/tmp/mission_controller_$STAMP.db"
    python3 -c "import sqlite3,sys; s=sqlite3.connect(sys.argv[1]); d=sqlite3.connect(sys.argv[2]); s.backup(d); d.close()" "$DB" "$SNAP"
    rsync -a "$SNAP" "$DEST/db/"
    rm -f "$SNAP"
fi
echo "Done. Free space on Pi: $(df -h "$DATA" | awk 'NR==2{print $4}')"
