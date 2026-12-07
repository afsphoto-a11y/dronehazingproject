package com.wildlifedrone.missioncontrol.dji

import android.os.SystemClock
import dji.sdk.keyvalue.key.BatteryKey
import dji.sdk.keyvalue.key.FlightControllerKey
import dji.sdk.keyvalue.key.KeyTools
import dji.v5.manager.KeyManager
import kotlin.math.abs

/** Latest readings from the aircraft, kept up to date by SDK key listeners. */
object DroneState {
    @Volatile var latitude: Double = Double.NaN
    @Volatile var longitude: Double = Double.NaN
    @Volatile var altitude: Double = Double.NaN          // metres; only DIFFERENCES are used
    @Volatile var lastLocationMs: Long = 0L              // SystemClock.elapsedRealtime of last position
    @Volatile var isFlying: Boolean = false
    @Volatile var satellites: Int = 0
    @Volatile var batteryPercent: Int = -1

    private val holder = Any()
    private var started = false

    @Synchronized
    fun start() {
        if (started) return
        started = true
        val km = KeyManager.getInstance()

        km.listen(KeyTools.createKey(FlightControllerKey.KeyAircraftLocation3D), holder) { _, value ->
            if (value != null && !value.latitude.isNaN() && !value.longitude.isNaN()) {
                latitude = value.latitude
                longitude = value.longitude
                altitude = value.altitude
                lastLocationMs = SystemClock.elapsedRealtime()
            }
        }
        km.listen(KeyTools.createKey(FlightControllerKey.KeyIsFlying), holder) { _, value ->
            isFlying = value ?: false
        }
        km.listen(KeyTools.createKey(FlightControllerKey.KeyGPSSatelliteCount), holder) { _, value ->
            satellites = value ?: 0
        }
        km.listen(KeyTools.createKey(BatteryKey.KeyChargeRemainingInPercent), holder) { _, value ->
            batteryPercent = value ?: -1
        }
    }

    /** Null if the aircraft position is good enough to rely on, otherwise a plain-English reason. */
    fun positionProblem(minSatellites: Int): String? {
        if (latitude.isNaN() || longitude.isNaN()) return "no GPS position from the aircraft yet"
        if (abs(latitude) < 0.001 && abs(longitude) < 0.001) return "aircraft GPS is not locked yet"
        if (SystemClock.elapsedRealtime() - lastLocationMs > 2_000) return "aircraft position data is stale"
        if (satellites < minSatellites) return "only $satellites GPS satellites (need $minSatellites)"
        return null
    }
}
