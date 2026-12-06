"""
mission_planner.py
--------------------
Pure-Python, dependency-free logic for turning a detection location into a
concrete flight mission (a list of GPS waypoints). Kept free of FastAPI/
pydantic imports on purpose so it can be unit-tested in total isolation
from the web framework -- the web layer (main.py) is just a thin wrapper
around this.

Coordinate math note:
    We can't just add meters to latitude/longitude -- degrees of longitude
    shrink as you move away from the equator (they get "squeezed" by
    cos(latitude)). This module converts a desired offset in meters to the
    correct degree offset for both axes, given the home latitude.
"""

import math
from dataclasses import dataclass, asdict
from typing import List

# Mean Earth radius in meters (WGS84 authalic radius approximation) --
# accurate enough for offsets of a few meters to a few hundred meters.
EARTH_RADIUS_M = 6_378_137.0


@dataclass
class Waypoint:
    sequence: int
    latitude: float
    longitude: float
    altitude_m: float
    action: str = "fly"  # "fly" | "capture_photo" | "hover" | "return_to_home" | "land"

    def to_dict(self) -> dict:
        return asdict(self)


def meters_to_degrees(dx_m: float, dy_m: float, origin_lat_deg: float) -> tuple:
    """
    Converts an (east, north) offset in meters at a given origin latitude
    into a (delta_longitude, delta_latitude) offset in degrees.

    dx_m: eastward offset in meters (positive = east)
    dy_m: northward offset in meters (positive = north)
    origin_lat_deg: latitude of the reference point, in degrees

    Returns: (delta_lon_deg, delta_lat_deg)
    """
    origin_lat_rad = math.radians(origin_lat_deg)

    delta_lat_deg = (dy_m / EARTH_RADIUS_M) * (180.0 / math.pi)
    delta_lon_deg = (dx_m / (EARTH_RADIUS_M * math.cos(origin_lat_rad))) * (180.0 / math.pi)

    return delta_lon_deg, delta_lat_deg


def generate_square_survey_mission(
    home_lat: float,
    home_lon: float,
    altitude_m: float = 5.0,
    leg_length_m: float = 20.0,
) -> List[Waypoint]:
    """
    Builds a square perimeter survey mission centered on the home point,
    matching the architecture's "square flight pattern" requirement:

        takeoff -> climb to altitude -> fly square perimeter
        (capturing imagery at each corner) -> return to home -> land

    home_lat, home_lon: GPS coordinates of the launch platform (also the
        detection site, in this simple design -- see note below).
    altitude_m: survey altitude. Architecture specifies 4-6m; default 5m.
    leg_length_m: length of each side of the square, in meters.

    Returns an ordered list of Waypoint objects. The DJI Mobile SDK
    WaypointMission builder on the Android side will consume exactly this
    list (see android_app/ for that side of the integration).

    Design note: this assumes the detection camera and the drone launch
    platform are co-located (a common setup for small survey drones on a
    fixed platform). If your camera trap and launch pad are in different
    places, extend the DetectionEvent payload to include camera GPS
    coordinates and use those as `home_lat`/`home_lon` here instead.
    """
    if altitude_m < 2 or altitude_m > 120:
        # DJI Mini 3 Pro's practical/legal ceiling in most jurisdictions is
        # 120m (400ft); we also guard against unreasonably low altitudes
        # that risk collision with vegetation/terrain.
        raise ValueError(f"altitude_m={altitude_m} is outside the safe/legal range (2-120m).")

    half = leg_length_m / 2.0

    # Square corners relative to center, in local (east, north) meters,
    # visited clockwise starting from the northeast corner.
    corner_offsets_m = [
        (half, half),    # NE
        (half, -half),   # SE
        (-half, -half),  # SW
        (-half, half),   # NW
    ]

    waypoints: List[Waypoint] = []
    seq = 0

    # 1. Takeoff / climb waypoint: straight up from home to survey altitude.
    waypoints.append(Waypoint(sequence=seq, latitude=home_lat, longitude=home_lon,
                               altitude_m=altitude_m, action="fly"))
    seq += 1

    # 2. Square perimeter corners, capturing a photo at each.
    for dx, dy in corner_offsets_m:
        dlon, dlat = meters_to_degrees(dx, dy, home_lat)
        waypoints.append(Waypoint(
            sequence=seq,
            latitude=round(home_lat + dlat, 8),
            longitude=round(home_lon + dlon, 8),
            altitude_m=altitude_m,
            action="capture_photo",
        ))
        seq += 1

    # 3. Return to home (still at altitude -- the DJI SDK's RTH behavior
    #    will handle the final descent/landing separately, but we encode
    #    an explicit "return_to_home" waypoint so mission logs are clear).
    waypoints.append(Waypoint(sequence=seq, latitude=home_lat, longitude=home_lon,
                               altitude_m=altitude_m, action="return_to_home"))
    seq += 1

    # 4. Land.
    waypoints.append(Waypoint(sequence=seq, latitude=home_lat, longitude=home_lon,
                               altitude_m=0.0, action="land"))

    return waypoints


def estimate_mission_duration_seconds(waypoints: List[Waypoint], cruise_speed_mps: float = 3.0) -> float:
    """
    Rough duration estimate used for logging/UI purposes only -- NOT used
    for flight safety decisions. Sums straight-line distances between
    consecutive waypoints and divides by an assumed cruise speed, plus a
    fixed overhead for takeoff/landing/photo capture pauses.

    Architecture target: 2-5 minutes per mission.
    """
    total_distance_m = 0.0
    for i in range(1, len(waypoints)):
        a, b = waypoints[i - 1], waypoints[i]
        dlon_deg = b.longitude - a.longitude
        dlat_deg = b.latitude - a.latitude
        origin_lat_rad = math.radians(a.latitude)

        dx_m = dlon_deg * (math.pi / 180.0) * EARTH_RADIUS_M * math.cos(origin_lat_rad)
        dy_m = dlat_deg * (math.pi / 180.0) * EARTH_RADIUS_M
        total_distance_m += math.hypot(dx_m, dy_m)

    flight_time_s = total_distance_m / max(cruise_speed_mps, 0.1)
    overhead_s = 20.0 * sum(1 for wp in waypoints if wp.action == "capture_photo")  # pause per photo
    overhead_s += 15.0  # takeoff + landing overhead

    return round(flight_time_s + overhead_s, 1)
