"""
config.py (Mission Controller)
--------------------------------
Central settings for the Mission Controller service.
"""

# GPS location of the drone launch platform. Used as the mission "home"
# point when a DetectionEventIn doesn't include its own camera_lat/lon.
# *** REPLACE WITH YOUR ACTUAL LAUNCH SITE COORDINATES BEFORE FLYING. ***
HOME_LAT = 39.6837
HOME_LON = -75.7497

# Flight parameters, matching the architecture doc's stated defaults.
DEFAULT_ALTITUDE_M = 5.0        # within the 4-6m survey altitude range
SURVEY_LEG_LENGTH_M = 20.0      # length of each side of the square pattern

# A detection must meet/exceed this confidence to generate a mission, as a
# second line of defense even if the AI layer's own threshold is looser.
MISSION_CONFIDENCE_THRESHOLD = 0.60

# If True, a new mission is generated only when there's no mission currently
# pending/dispatched/in_progress -- prevents launching multiple simultaneous
# missions off the back of rapid-fire detections from the same event.
ONE_ACTIVE_MISSION_AT_A_TIME = True

# A mission that is still pending/dispatched/in_progress after this many
# seconds is marked failed ("expired"). Without this, an app crash mid-flight
# would leave a mission "active" forever and block every future mission.
MISSION_EXPIRY_SECONDS = 1800
