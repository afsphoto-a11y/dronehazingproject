package com.wildlifedrone.missioncontrol.dji

import android.util.Log
import com.wildlifedrone.missioncontrol.network.Mission

/**
 * MissionExecutor.kt
 * --------------------
 * Converts a Mission (as returned by GET /api/missions/pending) into a DJI
 * waypoint flight mission and runs it on the DJI Mini 3 Pro.
 *
 * *** IMPORTANT CAVEAT ***
 * DJI Mobile SDK v5's waypoint mission API (WPMZ / Waypoint 2.0, built
 * around generating a KMZ mission file) has changed across SDK point
 * releases, and the exact class/method names below (WaypointMissionManager,
 * KMZFileGenerator, etc.) should be verified against the SDK version you
 * actually depend on in build.gradle -- check DJI's official sample app
 * (DJI-Mobile-SDK-V5 GitHub repo's "WaypointV2" or "wpmz" sample module)
 * before trusting this class to fly a real aircraft. Treat this file as a
 * structurally-correct first draft: the flow (build waypoints -> generate
 * mission -> upload -> start -> observe state -> report back) is right,
 * but re-verify every DJI API call against current docs.
 *
 * What IS solid here, independent of DJI API specifics:
 *   - The mapping from our own Waypoint/action model to flight behavior
 *   - The safety checks (altitude bounds already validated server-side;
 *     this class adds an aircraft-side sanity check too)
 *   - The status/telemetry reporting flow back to the Mission Controller
 */
class MissionExecutor(
    private val onStatusChange: (status: String, notes: String?) -> Unit,
    private val onTelemetry: (lat: Double?, lon: Double?, alt: Double?, batteryPct: Double?, status: String?) -> Unit,
) {

    companion object {
        private const val TAG = "MissionExecutor"
        // DJI Mini 3 Pro's practical altitude ceiling used as a client-side
        // sanity check, mirroring mission_planner.py's server-side check.
        private const val MAX_SAFE_ALTITUDE_M = 120.0
        private const val MIN_SAFE_ALTITUDE_M = 2.0
    }

    /**
     * Validates the mission's waypoints are within safe bounds before ever
     * touching the DJI SDK. This is intentionally redundant with the
     * server-side check in mission_planner.py -- never trust a single
     * layer of validation for anything that makes an aircraft fly.
     */
    private fun validateMission(mission: Mission): Result<Unit> {
        for (wp in mission.waypoints) {
            if (wp.altitude_m > MAX_SAFE_ALTITUDE_M || wp.altitude_m < 0) {
                return Result.failure(
                    IllegalArgumentException(
                        "Waypoint ${wp.sequence} altitude ${wp.altitude_m}m exceeds safe bounds."
                    )
                )
            }
        }
        if (mission.waypoints.none { it.action == "return_to_home" }) {
            return Result.failure(IllegalStateException("Mission has no return_to_home waypoint -- refusing to fly."))
        }
        return Result.success(Unit)
    }

    /**
     * Executes the mission end to end. Suspends until the mission finishes,
     * fails, or is aborted -- so callers should launch this from a
     * background coroutine, not the main thread.
     *
     * Reports status transitions (dispatched -> in_progress -> completed/
     * aborted/failed) and periodic telemetry via the callbacks passed into
     * the constructor, which MissionPollingService wires up to POST back to
     * the Mission Controller.
     */
    suspend fun execute(mission: Mission) {
        val validation = validateMission(mission)
        if (validation.isFailure) {
            val msg = validation.exceptionOrNull()?.message ?: "Unknown validation failure"
            Log.e(TAG, "Mission ${mission.id} failed validation: $msg")
            onStatusChange("failed", msg)
            return
        }

        try {
            onStatusChange("in_progress", "Takeoff initiated")

            // ---- TODO: replace this block with real DJI v5 SDK calls ----
            // Rough shape of what belongs here (verify exact API against
            // your SDK version's waypoint/wpmz sample code):
            //
            //   val kmzWaypoints = mission.waypoints.map { it.toDjiWaypoint() }
            //   val kmzFile = WaypointMissionKMZFileGenerator.generate(kmzWaypoints, missionConfig)
            //   val uploadResult = WaypointMissionManager.getInstance().pushKMZFileToAircraft(kmzFile)
            //   WaypointMissionManager.getInstance().startMission(...)
            //
            //   Subscribe to mission execution state updates (DJI exposes
            //   this via a listener/flow) and, for each update:
            //     - map the DJI execution state to one of our own statuses
            //     - pull current aircraft telemetry (lat/lon/alt/battery)
            //       from FlightControllerState / BatteryManager and forward
            //       it via onTelemetry(...) roughly every 1-2 seconds
            //
            // This sample fires a single "in flight" telemetry callback per
            // waypoint and then reports completion. It exists so the rest of
            // the codebase (the Mission Controller side, tests, UI) has
            // something to compile and integrate against while the real DJI
            // wiring is finished in Android Studio.
            simulateFlightForIntegrationTesting(mission)
            // ---- end TODO block ----

            onStatusChange("completed", "Survey complete, returned to home and landed.")
        } catch (e: Exception) {
            Log.e(TAG, "Mission ${mission.id} failed during execution", e)
            onStatusChange("failed", e.message ?: "Unknown execution error")
        }
    }

    /**
     * Placeholder used only until the real DJI SDK calls above are wired
     * in. Delete this once MissionExecutor actually talks to the aircraft.
     */
    private suspend fun simulateFlightForIntegrationTesting(mission: Mission) {
        for (wp in mission.waypoints) {
            onTelemetry(wp.latitude, wp.longitude, wp.altitude_m, 90.0, "en_route_wp_${wp.sequence}")
            kotlinx.coroutines.delay(500)
        }
    }
}
