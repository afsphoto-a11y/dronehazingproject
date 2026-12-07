package com.wildlifedrone.missioncontrol.dji

import android.os.SystemClock
import com.wildlifedrone.missioncontrol.AppState
import com.wildlifedrone.missioncontrol.network.Mission
import com.wildlifedrone.missioncontrol.network.Waypoint
import dji.sdk.keyvalue.key.CameraKey
import dji.sdk.keyvalue.key.FlightControllerKey
import dji.sdk.keyvalue.key.KeyTools
import dji.sdk.keyvalue.value.common.ComponentIndexType
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlin.math.abs
import kotlin.math.hypot

/**
 * Flies one mission on the DJI Mini 3 Pro.
 *
 * The Mini 3 Pro has NO built-in waypoint missions (DJI confirmed this), so this app flies
 * the route itself with "virtual stick": it sends velocity commands about 10 times a second
 * and steers toward each waypoint using the aircraft's GPS. Consequences:
 *   - the tablet and remote controller must stay connected for the whole flight;
 *   - the pilot can always take over: ABORT in the app, or the RC's return-to-home button;
 *   - if commands stop, the aircraft simply hovers.
 *
 * Use a NEW instance for every mission.
 */
class MissionExecutor(
    private val onStatus: suspend (status: String, notes: String?) -> Unit,
    private val onTelemetry: suspend (lat: Double?, lon: Double?, relAlt: Double?, battery: Double?, status: String?) -> Unit,
) {
    private enum class AbortAction { HOVER, LAND, RTH }

    private class MissionAbort(
        message: String,
        val action: AbortAction,
        val status: String = "aborted",
    ) : Exception(message)

    companion object {
        // ---- preflight limits
        private const val MIN_SATS_PREFLIGHT = 10
        private const val MIN_BATTERY_PREFLIGHT = 50
        private const val MAX_START_OFFSET_M = 20.0      // aircraft must be this close to the station position
        private const val MIN_MISSION_ALT_M = 2.0
        private const val MAX_MISSION_ALT_M = 30.0
        private const val MAX_WAYPOINT_RADIUS_M = 45.0

        // ---- in-flight safety limits (any breach aborts)
        private const val MIN_SATS_IN_FLIGHT = 6
        private const val MIN_BATTERY_IN_FLIGHT = 25
        private const val MAX_RADIUS_M = 60.0            // geofence around the station
        private const val MAX_ALTITUDE_M = 35.0
        private const val MAX_MISSION_MS = 12 * 60_000L
        private const val WAYPOINT_TIMEOUT_MS = 75_000L
        private const val STALE_HOLD_MS = 1_500L         // position older than this: stop and wait
        private const val STALE_ABORT_MS = 5_000L        // ... and older than this: abort

        // ---- control tuning (see FlightMath)
        private const val SEND_PERIOD_MS = 100L
        private const val MAX_H_SPEED = 2.0
        private const val KP_H = 0.5
        private const val KP_V = 0.8
        private const val MAX_UP = 1.0
        private const val MAX_DOWN = 0.7
        private const val ALT_DEADBAND = 0.2
        private const val ARRIVE_RADIUS_M = 1.5
        private const val ALT_TOLERANCE_M = 0.8
        private const val CLIMB_FIRST_BELOW_M = 1.0      // no sideways flight until within this of target altitude

        private const val HOVER_BEFORE_PHOTO_MS = 1_500L
        private const val AFTER_PHOTO_MS = 2_000L
        private const val LANDING_TIMEOUT_MS = 90_000L
    }

    @Volatile private var cmdEast = 0.0
    @Volatile private var cmdNorth = 0.0
    @Volatile private var cmdUp = 0.0
    @Volatile private var sticksActive = false
    @Volatile private var phase = "preflight"

    private lateinit var mission: Mission
    private var startAlt = 0.0
    private var startMs = 0L
    private var photosTaken = 0
    private var photosFailed = 0

    suspend fun execute(missionToFly: Mission) {
        mission = missionToFly
        val problem = preflight(mission)
        if (problem != null) {
            AppState.log("PREFLIGHT FAILED: $problem")
            onStatus("failed", "Preflight: $problem")
            return
        }

        startAlt = DroneState.altitude
        startMs = SystemClock.elapsedRealtime()

        coroutineScope {
            val sender = launch(Dispatchers.Default) {
                while (isActive) {
                    if (sticksActive) {
                        try {
                            DjiControl.sendStick(cmdEast, cmdNorth, cmdUp)
                        } catch (e: Exception) {
                            AppState.log("stick send error: ${e.message}")
                        }
                    }
                    delay(SEND_PERIOD_MS)
                }
            }
            val telemetry = launch {
                while (isActive) {
                    try {
                        onTelemetry(
                            DroneState.latitude, DroneState.longitude, DroneState.altitude - startAlt,
                            DroneState.batteryPercent.toDouble(), phase,
                        )
                    } catch (e: Exception) {
                        // telemetry is best-effort
                    }
                    delay(1_500)
                }
            }

            var finalStatus = "completed"
            var finalNote = ""
            try {
                onStatus("in_progress", "Takeoff")
                fly()
                finalNote = "Survey complete: $photosTaken photos" +
                    (if (photosFailed > 0) " ($photosFailed photo commands failed; is the camera in Photo mode?)" else "") +
                    "; landed."
                if (!landedConfirmed) finalNote = "Survey complete, but landing was not confirmed after " +
                    "${LANDING_TIMEOUT_MS / 1000}s. Check the aircraft. $photosTaken photos."
            } catch (e: MissionAbort) {
                AppState.log("ABORT: ${e.message}")
                emergency(e)
                finalStatus = e.status
                finalNote = "${e.message} (action: ${e.action.name.lowercase()}, phase: $phase)"
            } catch (e: CancellationException) {
                withContext(NonCancellable) { emergency(MissionAbort("App stopped mid-flight", AbortAction.RTH)) }
                throw e
            } catch (e: Exception) {
                AppState.log("UNEXPECTED ERROR: $e")
                val abort = MissionAbort("Unexpected error: ${e.message}", AbortAction.RTH, "failed")
                emergency(abort)
                finalStatus = "failed"
                finalNote = "${abort.message} (phase: $phase)"
            } finally {
                sticksActive = false
                sender.cancel()
                telemetry.cancel()
            }
            onStatus(finalStatus, finalNote)
        }
    }

    @Volatile private var landedConfirmed = true

    // ------------------------------------------------------------------ preflight

    private fun preflight(m: Mission): String? {
        if (!AppState.dji.isReady()) return "DJI SDK not ready or aircraft not connected"

        val wps = m.waypoints.sortedBy { it.sequence }
        if (wps.isEmpty()) return "mission has no waypoints"
        if (wps.last().action != "land") return "mission does not end with a land step"
        if (wps.none { it.action == "return_to_home" }) return "mission has no return_to_home step"
        for (wp in wps) {
            if (wp.action != "land") {
                if (wp.altitude_m < MIN_MISSION_ALT_M) return "waypoint ${wp.sequence} altitude ${wp.altitude_m} m is below $MIN_MISSION_ALT_M m"
                if (wp.altitude_m > MAX_MISSION_ALT_M) return "waypoint ${wp.sequence} altitude ${wp.altitude_m} m is above the app limit of $MAX_MISSION_ALT_M m"
            }
            val r = FlightMath.distanceMeters(m.home_lat, m.home_lon, wp.latitude, wp.longitude)
            if (r > MAX_WAYPOINT_RADIUS_M) return "waypoint ${wp.sequence} is ${r.toInt()} m from the station (limit ${MAX_WAYPOINT_RADIUS_M.toInt()} m)"
        }

        DroneState.positionProblem(MIN_SATS_PREFLIGHT)?.let { return it }
        if (DroneState.isFlying) return "aircraft is already flying"
        val bat = DroneState.batteryPercent
        if (bat < 0) return "battery level unknown"
        if (bat < MIN_BATTERY_PREFLIGHT) return "battery is $bat% (need at least $MIN_BATTERY_PREFLIGHT%)"

        val d = FlightMath.distanceMeters(DroneState.latitude, DroneState.longitude, m.home_lat, m.home_lon)
        if (d > MAX_START_OFFSET_M) {
            return "the aircraft is ${d.toInt()} m from the station position saved on the Pi " +
                "(${"%.6f".format(m.home_lat)}, ${"%.6f".format(m.home_lon)}). If the station was moved, " +
                "press 'Set station position from aircraft GPS', then trigger the mission again"
        }
        return null
    }

    // ------------------------------------------------------------------ the flight

    private suspend fun fly() {
        phase = "takeoff"
        if (!DjiControl.action("Takeoff", KeyTools.createKey(FlightControllerKey.KeyStartTakeoff))) {
            throw MissionAbort("Takeoff command refused by the aircraft", AbortAction.HOVER, "failed")
        }
        val airborne = waitUntil(20_000) { DroneState.isFlying && DroneState.altitude - startAlt >= 0.7 }
        if (!airborne) throw MissionAbort("Aircraft did not lift off", AbortAction.LAND, "failed")

        phase = "virtual_stick"
        if (!DjiControl.enableVirtualStick()) {
            throw MissionAbort("Could not take virtual-stick control", AbortAction.LAND, "failed")
        }
        sticksActive = true

        for (wp in mission.waypoints.sortedBy { it.sequence }) {
            when (wp.action) {
                "land" -> land()
                "return_to_home" -> {
                    phase = "returning"
                    flyTo(wp)
                }
                "capture_photo" -> {
                    phase = "wp_${wp.sequence}"
                    flyTo(wp)
                    capturePhoto()
                }
                else -> {
                    phase = "wp_${wp.sequence}"
                    flyTo(wp)
                }
            }
        }
    }

    private suspend fun flyTo(wp: Waypoint) {
        val legStart = SystemClock.elapsedRealtime()
        var climbCheckAt = 0L
        var climbCheckRel = 0.0
        var climbChecked = false

        while (true) {
            guard()
            val now = SystemClock.elapsedRealtime()
            if (now - DroneState.lastLocationMs > STALE_HOLD_MS) {
                stopMotion()
                delay(SEND_PERIOD_MS)
                continue
            }

            val rel = DroneState.altitude - startAlt
            val (e, n) = FlightMath.offsetMeters(DroneState.latitude, DroneState.longitude, wp.latitude, wp.longitude)
            val dist = hypot(e, n)
            val altErr = wp.altitude_m - rel

            if (dist <= ARRIVE_RADIUS_M && abs(altErr) <= ALT_TOLERANCE_M) {
                stopMotion()
                return
            }
            if (now - legStart > WAYPOINT_TIMEOUT_MS) {
                throw MissionAbort("Waypoint ${wp.sequence} not reached within ${WAYPOINT_TIMEOUT_MS / 1000}s", AbortAction.RTH)
            }

            // Sanity check on the climb: if told to climb and the aircraft isn't climbing, something
            // is wrong (e.g. wrong direction), so stop immediately rather than keep driving it.
            if (altErr > 1.5) {
                if (!climbChecked && climbCheckAt == 0L) {
                    climbCheckAt = now
                    climbCheckRel = rel
                } else if (!climbChecked && now - climbCheckAt > 4_000) {
                    climbChecked = true
                    if (rel - climbCheckRel < 0.3) {
                        throw MissionAbort("Aircraft is not climbing when commanded to", AbortAction.LAND)
                    }
                }
            }

            val climbingFirst = altErr > CLIMB_FIRST_BELOW_M
            val (vE, vN) = if (climbingFirst) Pair(0.0, 0.0) else FlightMath.horizontalVelocity(e, n, MAX_H_SPEED, KP_H)
            cmdEast = vE
            cmdNorth = vN
            cmdUp = FlightMath.verticalVelocity(altErr, KP_V, MAX_UP, MAX_DOWN, ALT_DEADBAND)
            delay(SEND_PERIOD_MS)
        }
    }

    private suspend fun capturePhoto() {
        stopMotion()
        guardedDelay(HOVER_BEFORE_PHOTO_MS)
        val ok = DjiControl.action(
            "Photo",
            KeyTools.createKey(CameraKey.KeyStartShootPhoto, ComponentIndexType.LEFT_OR_MAIN),
        )
        if (ok) photosTaken++ else photosFailed++
        guardedDelay(AFTER_PHOTO_MS)
    }

    private suspend fun land() {
        phase = "landing"
        stopMotion()
        guardedDelay(1_000)
        sticksActive = false
        DjiControl.disableVirtualStick()
        if (!DjiControl.action("Auto-landing", KeyTools.createKey(FlightControllerKey.KeyStartAutoLanding))) {
            throw MissionAbort("Auto-landing command refused: land manually with the sticks", AbortAction.HOVER)
        }
        landedConfirmed = waitUntilQuiet(LANDING_TIMEOUT_MS) { !DroneState.isFlying }
    }

    // ------------------------------------------------------------------ safety

    private fun guard() {
        if (AppState.abortRequested) throw MissionAbort("Operator pressed ABORT", AbortAction.HOVER)
        if (!AppState.dji.isReady()) throw MissionAbort("Aircraft link lost", AbortAction.RTH)

        val age = SystemClock.elapsedRealtime() - DroneState.lastLocationMs
        if (age > STALE_ABORT_MS) throw MissionAbort("No aircraft position for ${age / 1000}s", AbortAction.RTH)
        if (DroneState.satellites < MIN_SATS_IN_FLIGHT) {
            throw MissionAbort("GPS degraded (${DroneState.satellites} satellites)", AbortAction.RTH)
        }
        val bat = DroneState.batteryPercent
        if (bat in 0..MIN_BATTERY_IN_FLIGHT) throw MissionAbort("Battery low ($bat%)", AbortAction.RTH)

        val fromStation = FlightMath.distanceMeters(DroneState.latitude, DroneState.longitude, mission.home_lat, mission.home_lon)
        if (fromStation > MAX_RADIUS_M) {
            throw MissionAbort("Aircraft is ${fromStation.toInt()} m from the station (limit ${MAX_RADIUS_M.toInt()} m)", AbortAction.RTH)
        }
        if (DroneState.altitude - startAlt > MAX_ALTITUDE_M) throw MissionAbort("Altitude limit exceeded", AbortAction.RTH)
        if (SystemClock.elapsedRealtime() - startMs > MAX_MISSION_MS) {
            throw MissionAbort("Mission exceeded ${MAX_MISSION_MS / 60_000} minutes", AbortAction.RTH)
        }
    }

    /** Called when something went wrong: stop moving, give the sticks back, then hover / land / go home. */
    private suspend fun emergency(abort: MissionAbort) {
        withContext(NonCancellable) {
            stopMotion()
            delay(400)                  // a few zero-velocity commands go out: the aircraft brakes
            sticksActive = false
            DjiControl.disableVirtualStick()
            when (abort.action) {
                AbortAction.HOVER -> AppState.log("Control released: aircraft is hovering. Fly it with the sticks.")
                AbortAction.LAND -> {
                    DjiControl.action("Auto-landing", KeyTools.createKey(FlightControllerKey.KeyStartAutoLanding))
                }
                AbortAction.RTH -> {
                    DjiControl.action("Return-to-home", KeyTools.createKey(FlightControllerKey.KeyStartGoHome))
                }
            }
        }
    }

    // ------------------------------------------------------------------ helpers

    private fun stopMotion() {
        cmdEast = 0.0
        cmdNorth = 0.0
        cmdUp = 0.0
    }

    /** Waits for a condition; throws if the operator aborts. Returns false on timeout. */
    private suspend fun waitUntil(timeoutMs: Long, condition: () -> Boolean): Boolean {
        val end = SystemClock.elapsedRealtime() + timeoutMs
        while (SystemClock.elapsedRealtime() < end) {
            if (condition()) return true
            if (AppState.abortRequested) throw MissionAbort("Operator pressed ABORT", AbortAction.HOVER)
            delay(100)
        }
        return condition()
    }

    private suspend fun waitUntilQuiet(timeoutMs: Long, condition: () -> Boolean): Boolean {
        val end = SystemClock.elapsedRealtime() + timeoutMs
        while (SystemClock.elapsedRealtime() < end) {
            if (condition()) return true
            delay(250)
        }
        return condition()
    }

    private suspend fun guardedDelay(ms: Long) {
        val end = SystemClock.elapsedRealtime() + ms
        while (SystemClock.elapsedRealtime() < end) {
            guard()
            delay(100)
        }
    }
}
