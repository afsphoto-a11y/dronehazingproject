package com.wildlifedrone.missioncontrol.dji

import android.content.Context
import com.wildlifedrone.missioncontrol.AppState
import dji.v5.common.error.IDJIError
import dji.v5.common.register.DJISDKInitEvent
import dji.v5.manager.SDKManager
import dji.v5.manager.interfaces.SDKManagerCallback

/**
 * Starts the DJI SDK and tracks whether it is registered and an aircraft is connected.
 *
 * The SDK needs a one-time internet connection to validate the API key with DJI
 * (the tablet can use any normal Wi-Fi or hotspot for that), and also needs the
 * remote controller plugged in by USB for the aircraft to show as connected.
 */
class DjiRegistrationManager(private val appContext: Context) {

    @Volatile
    var registered: Boolean = false
        private set

    @Volatile
    var productConnected: Boolean = false
        private set

    @Volatile
    var statusText: String = "DJI SDK starting..."
        private set

    fun isReady(): Boolean = registered && productConnected

    fun initialize() {
        SDKManager.getInstance().init(appContext, object : SDKManagerCallback {

            override fun onInitProcess(event: DJISDKInitEvent?, totalProcess: Int) {
                AppState.log("DJI SDK init: $event")
                // The SDK must be told to register only AFTER it reports that initialisation is complete.
                if (event == DJISDKInitEvent.INITIALIZE_COMPLETE) {
                    statusText = "DJI SDK initialised, registering key..."
                    SDKManager.getInstance().registerApp()
                }
            }

            override fun onRegisterSuccess() {
                registered = true
                statusText = "DJI SDK registered"
                AppState.log("DJI SDK registered.")
            }

            override fun onRegisterFailure(error: IDJIError?) {
                registered = false
                statusText = "DJI registration FAILED: ${error?.description() ?: "unknown"}"
                AppState.log(statusText)
            }

            override fun onProductConnect(productId: Int) {
                productConnected = true
                AppState.log("Aircraft connected (id=$productId).")
                DroneState.start()
            }

            override fun onProductDisconnect(productId: Int) {
                productConnected = false
                AppState.log("Aircraft DISCONNECTED (id=$productId).")
            }

            override fun onProductChanged(productId: Int) {
                AppState.log("Aircraft product changed (id=$productId).")
            }

            override fun onDatabaseDownloadProgress(current: Long, total: Long) {
                // DJI downloads its fly-safe (no-fly-zone) database on first run.
                statusText = "DJI downloading fly-safe database: $current / $total"
            }
        })
    }
}
