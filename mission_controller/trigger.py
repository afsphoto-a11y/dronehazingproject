"""
trigger.py -- start a mission by hand (no camera detection needed).

    python trigger.py                          # default mission, label "manual"
    python trigger.py --label goose --notes "trial 12, windy"
    python trigger.py --altitude 6 --leg 25
    python trigger.py --url http://192.168.1.50:8000    # from another machine

Prints the mission id on success. Refuses (and says so) if a mission is
already pending or in progress. Uses only the Python standard library.
"""

import argparse
import json
import sys
import urllib.error
import urllib.request

parser = argparse.ArgumentParser(description="Manually trigger a drone mission")
parser.add_argument("--url", default="http://127.0.0.1:8000", help="Mission Controller address")
parser.add_argument("--label", default="manual", help="label stored with the event (goose, deer, trial name...)")
parser.add_argument("--notes", default=None)
parser.add_argument("--altitude", type=float, default=None, help="metres (default from config)")
parser.add_argument("--leg", type=float, default=None, help="square side length in metres (default from config)")
args = parser.parse_args()

body = {"label": args.label, "notes": args.notes,
        "altitude_m": args.altitude, "leg_length_m": args.leg}
req = urllib.request.Request(args.url.rstrip("/") + "/api/missions/manual",
                             data=json.dumps(body).encode(),
                             headers={"Content-Type": "application/json"}, method="POST")
try:
    with urllib.request.urlopen(req, timeout=10) as resp:
        m = json.load(resp)["mission"]
        print(f"Mission {m['id']} created (altitude {m['altitude_m']} m, "
              f"~{m['estimated_duration_s']:.0f} s). The Android app will pick it up.")
except urllib.error.HTTPError as e:
    print(f"Not started: {json.load(e).get('detail', e.code)}")
    sys.exit(1)
except urllib.error.URLError as e:
    print(f"Could not reach the Mission Controller at {args.url}: {e.reason}")
    sys.exit(2)
