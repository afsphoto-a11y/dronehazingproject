package com.wildlifedrone.missioncontrol.dji

import com.wildlifedrone.missioncontrol.AppState
import dji.sdk.keyvalue.key.DJIKey
import dji.sdk.keyvalue.value.flightcontroller.FlightCoordinateSystem
import dji.sdk.keyvalue.value.flightcontroller.RollPitchControlMode
import dji.sdk.keyvalue.value.flightcontroller.VerticalControlMode
import dji.sdk.keyvalue.value.flightcontroller.VirtualStickFlightControlParam
import dji.sdk.keyvalue.value.flightcontroller.YawControlMode
import dji.v5.common.callback.CommonCallbacks
import dji.v5.common.error.IDJIError
import dji.v5.manager.KeyManager
import dji.v5.manager.aircraft.virtualstick.VirtualStickManager
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlin.coroutines.resume

/** Thin suspend wrappers around the DJI SDK calls the mission needs. */
object DjiControl {
    /** Hard cap on what we will ever send, whatever the caller asks for. */
    private const val HARD_MAX_HORIZONTAL_MS = 3.0
    private const val HARD_MAX_VERTICAL_MS = 1.5

    private var vsInitialised = false

    /** Runs a one-shot aircraft/camera action (takeoff, landing, go-home, shoot photo). True on success. */
    suspend fun <P, R> action(name: String, key: DJIKey.ActionKey<P, R>, param: P? = null): Boolean =
        suspendCancellableCoroutine { cont ->
            KeyManager.getInstance().performAction(key, param, object : CommonCallbacks.CompletionCallbackWithParam<R> {
                override fun onSuccess(result: R?) {
                    AppState.log("$name: OK")
                    if (cont.isActive) cont.resume(true)
                }

                override fun onFailure(error: IDJIError) {
                    AppState.log("$name FAILED: ${error.description()}")
                    if (cont.isActive) cont.resume(false)
                }
            })
        }

    suspend fun enableVirtualStick(): Boolean = suspendCancellableCoroutine { cont ->
        val vsm = VirtualStickManager.getInstance()
        if (!vsInitialised) {
            vsm.init()
            vsInitialised = true
        }
        vsm.enableVirtualStick(object : CommonCallbacks.CompletionCallback {
            override fun onSuccess() {
                vsm.setVirtualStickAdvancedModeEnabled(true)
                AppState.log("Virtual stick enabled.")
                if (cont.isActive) cont.resume(true)
            }

            override fun onFailure(error: IDJIError) {
                AppState.log("Virtual stick enable FAILED: ${error.description()}")
                if (cont.isActive) cont.resume(false)
            }
        })
    }

    /** Hands control back to the remote controller's sticks. Safe to call when not enabled. */
    suspend fun disableVirtualStick(): Boolean = suspendCancellableCoroutine { cont ->
        val vsm = VirtualStickManager.getInstance()
        vsm.setVirtualStickAdvancedModeEnabled(false)
        vsm.disableVirtualStick(object : CommonCallbacks.CompletionCallback {
            override fun onSuccess() {
                AppState.log("Virtual stick released; sticks are live.")
                if (cont.isActive) cont.resume(true)
            }

            override fun onFailure(error: IDJIError) {
                AppState.log("Virtual stick disable: ${error.description()}")
                if (cont.isActive) cont.resume(false)
            }
        })
    }

    /**
     * Sends one velocity command. Must be repeated several times a second: the aircraft
     * hovers if commands stop arriving.
     *
     * In the GROUND frame DJI maps pitch -> EAST velocity and roll -> NORTH velocity
     * (the opposite of what the names suggest). Documented by DJI and confirmed in an
     * independent Mini 3 Pro project. Verify in the ground test before the first real flight.
     */
    fun sendStick(eastMs: Double, northMs: Double, upMs: Double) {
        val p = VirtualStickFlightControlParam()
        p.setRollPitchControlMode(RollPitchControlMode.VELOCITY)
        p.setVerticalControlMode(VerticalControlMode.VELOCITY)
        p.setYawControlMode(YawControlMode.ANGULAR_VELOCITY)
        p.setRollPitchCoordinateSystem(FlightCoordinateSystem.GROUND)
        p.setPitch(eastMs.coerceIn(-HARD_MAX_HORIZONTAL_MS, HARD_MAX_HORIZONTAL_MS))
        p.setRoll(northMs.coerceIn(-HARD_MAX_HORIZONTAL_MS, HARD_MAX_HORIZONTAL_MS))
        p.setYaw(0.0)                                   // 0 deg/s: hold heading
        p.setVerticalThrottle(upMs.coerceIn(-HARD_MAX_VERTICAL_MS, HARD_MAX_VERTICAL_MS))
        VirtualStickManager.getInstance().sendVirtualStickAdvancedParam(p)
    }
}
