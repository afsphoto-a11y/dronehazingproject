"""
home_store.py
-------------
Remembers where the (mobile) launch station currently is.

The station gets moved between sites, so the launch position is NOT a
hardcoded setting. It is entered each time the station is set up (phone page
/trigger, or the Android app's "Set from drone GPS" button) and saved to
data/home.json so a Pi reboot at the same spot doesn't lose it.

Until a position has been entered, no mission can be created.
Standard library only.
"""

import json
import math
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

HOME_FILE = Path(__file__).resolve().parent / "data" / "home.json"


def validate(lat: float, lon: float) -> None:
    """Raises ValueError if the coordinates can't be a real position."""
    for name, v in (("latitude", lat), ("longitude", lon)):
        if v is None or isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            raise ValueError(f"{name} must be a number")
    if not -90.0 <= lat <= 90.0:
        raise ValueError("latitude must be between -90 and 90")
    if not -180.0 <= lon <= 180.0:
        raise ValueError("longitude must be between -180 and 180")
    if abs(lat) < 0.001 and abs(lon) < 0.001:
        raise ValueError("0,0 is not a real launch position (usually a GPS-not-ready value)")


def set_home(lat: float, lon: float, source: str = "manual") -> dict:
    """Validates and saves the station position. Returns the saved record."""
    validate(lat, lon)
    record = {
        "lat": round(float(lat), 7),
        "lon": round(float(lon), 7),
        "set_at": datetime.now(timezone.utc).isoformat(),
        "source": source,
    }
    HOME_FILE.parent.mkdir(parents=True, exist_ok=True)
    # Write to a temp file then rename, so a power cut can't leave a half-written file.
    fd, tmp = tempfile.mkstemp(dir=str(HOME_FILE.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(record, f)
        os.replace(tmp, HOME_FILE)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return record


def get_home() -> Optional[dict]:
    """Returns the saved record (with age_minutes added), or None if never set or unreadable."""
    try:
        record = json.loads(HOME_FILE.read_text())
        validate(record["lat"], record["lon"])
        set_at = datetime.fromisoformat(record["set_at"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    record["age_minutes"] = round((datetime.now(timezone.utc) - set_at).total_seconds() / 60.0, 1)
    return record


def clear_home() -> None:
    try:
        HOME_FILE.unlink()
    except FileNotFoundError:
        pass


def parse_latlon(text: str):
    """
    Parses what people paste from a maps app: "39.6837, -75.7497",
    "39.6837 -75.7497", or "39.6837,-75.7497". Returns (lat, lon) floats.
    """
    cleaned = text.replace(",", " ").replace(";", " ").split()
    if len(cleaned) != 2:
        raise ValueError("Enter two numbers: latitude then longitude, e.g. 39.6837, -75.7497")
    try:
        lat, lon = float(cleaned[0]), float(cleaned[1])
    except ValueError:
        raise ValueError("Couldn't read those as numbers (use decimal degrees, e.g. 39.6837, -75.7497)")
    validate(lat, lon)
    return lat, lon
