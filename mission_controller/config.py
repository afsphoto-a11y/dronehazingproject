"""
config.py (Mission Controller)
--------------------------------
Central settings for the Mission Controller service.
"""

# NOTE: there is deliberately no HOME_LAT / HOME_LON here any more. The station
# is mobile, so its position is entered each time it is moved (phone page
# /trigger, or the Android app's "Set from drone GPS") and saved by
# home_store.py in data/home.json. No mission is created until it is set.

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
