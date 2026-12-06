package com.wildlifedrone.missioncontrol.dji

import android.content.Context
import android.util.Log
import dji.v5.common.error.IDJIError
import dji.v5.common.register.DJISDKInitEvent
import dji.v5.manager.SDKManager
import dji.v5.manager.interfaces.SDKManagerCallback

/**
 * DjiRegistrationManager.kt
 * ---------------------------
 * Wraps DJI Mobile SDK v5's registration/initialization flow (Layer 4:
 * "establish communication with aircraft").
 *
 * IMPORTANT SETUP STEPS (not code -- these must be done in the DJI Developer
 * Center and your Gradle files before any of this will work):
 *   1. Register an app at https://developer.dji.com and obtain an API key.
 *   2. Add the API key to AndroidManifest.xml:
 *        <meta-data android:name="com.dji.sdk.API_KEY" android:value="YOUR_KEY_HERE" />
 *   3. Add the DJI Mobile SDK v5 Maven dependency to app/build.gradle
 *      (see DJI's official v5 SDK setup guide for the current artifact
 *      coordinates -- these change between SDK releases, so always check
 *      developer.dji.com rather than hardcoding a version here).
 *   4. The app needs internet access at least once to validate the key
 *      against DJI's servers, even though the actual flight control
 *      communication with the aircraft happens locally.
 *
 * This class is a thin wrapper: it exists so the rest of the app (mission
 * polling, mission execution) can just call `registrationManager.isReady()`
 * rather than dealing with SDKManager's callback-based API directly.
 */
class DjiRegistrationManager(private val appContext: Context) {

    companion object {
        private const val TAG = "DjiRegistrationManager"
    }

    @Volatile
    private var productConnected = false

    @Volatile
    private var registrationSucceeded = false

    fun isReady(): Boolean = registrationSucceeded && productConnected

    /**
     * Kicks off SDK registration. Call this once, early (e.g. in
     * Application.onCreate() or MainActivity.onCreate()).
     *
     * onReady: called once registration succeeds AND an aircraft is
     *          connected/bound -- this is the signal that it's safe to
     *          start polling for and executing missions.
     * onError: called if registration fails (bad API key, no internet for
     *          the initial validation, etc).
     */
    fun initialize(onReady: () -> Unit, onError: (String) -> Unit) {
        SDKManager.getInstance().init(appContext, object : SDKManagerCallback {

            override fun onRegisterSuccess() {
                Log.i(TAG, "DJI SDK registration succeeded.")
                registrationSucceeded = true
                if (productConnected) onReady()
            }

            override fun onRegisterFailure(error: IDJIError?) {
                val message = "DJI SDK registration failed: ${error?.description() ?: "unknown error"}"
                Log.e(TAG, message)
                onError(message)
            }

            override fun onProductConnect(productId: Int) {
                Log.i(TAG, "Aircraft connected, productId=$productId")
                productConnected = true
                if (registrationSucceeded) onReady()
            }

            override fun onProductDisconnect(productId: Int) {
                Log.w(TAG, "Aircraft disconnected, productId=$productId")
                productConnected = false
            }

            override fun onProductChanged(productId: Int) {
                Log.i(TAG, "Aircraft product changed, productId=$productId")
            }

            override fun onInitProcess(event: DJISDKInitEvent?, totalProcess: Int) {
                Log.d(TAG, "SDK init process: $event ($totalProcess)")
            }

            override fun onDatabaseDownloadProgress(current: Long, total: Long) {
                // DJI downloads a fly-safe/no-fly-zone database on first run.
                // Worth surfacing progress in your UI so the operator knows
                // why the app isn't ready yet.
                Log.d(TAG, "Fly-safe database download: $current / $total")
            }
        })
    }
}
