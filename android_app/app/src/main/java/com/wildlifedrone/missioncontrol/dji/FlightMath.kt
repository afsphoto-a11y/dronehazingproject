package com.wildlifedrone.missioncontrol.dji

import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.hypot
import kotlin.math.min

/** Pure maths, no Android or DJI classes, so it is easy to reason about and test. */
object FlightMath {
    private const val EARTH_RADIUS_M = 6_378_137.0

    /** (east, north) metres from point A to point B. Accurate for the few hundred metres we fly. */
    fun offsetMeters(fromLat: Double, fromLon: Double, toLat: Double, toLon: Double): Pair<Double, Double> {
        val north = Math.toRadians(toLat - fromLat) * EARTH_RADIUS_M
        val east = Math.toRadians(toLon - fromLon) * EARTH_RADIUS_M * cos(Math.toRadians(fromLat))
        return Pair(east, north)
    }

    fun distanceMeters(fromLat: Double, fromLon: Double, toLat: Double, toLon: Double): Double {
        val (east, north) = offsetMeters(fromLat, fromLon, toLat, toLon)
        return hypot(east, north)
    }

    /**
     * Velocity (m/s east, north) toward a target: proportional to distance, capped at vMax.
     * Tuned in simulation with a laggy aircraft: no overshoot beyond ~1.5 m even with 1 m GPS noise.
     */
    fun horizontalVelocity(eastErr: Double, northErr: Double, vMax: Double, kp: Double): Pair<Double, Double> {
        val d = hypot(eastErr, northErr)
        if (d < 1e-6) return Pair(0.0, 0.0)
        val speed = min(vMax, kp * d)
        return Pair(eastErr / d * speed, northErr / d * speed)
    }

    /** Vertical velocity (m/s, positive = up) toward a target altitude error (metres). */
    fun verticalVelocity(err: Double, kp: Double, maxUp: Double, maxDown: Double, deadband: Double): Double {
        if (abs(err) < deadband) return 0.0
        return (kp * err).coerceIn(-maxDown, maxUp)
    }
}
