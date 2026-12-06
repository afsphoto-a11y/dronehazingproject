package com.wildlifedrone.missioncontrol.service

import android.app.Notification
import android.app.Service
import android.content.Intent
import android.os.Build
import android.os.IBinder
import android.util.Log
import androidx.core.app.NotificationCompat
import com.wildlifedrone.missioncontrol.dji.DjiRegistrationManager
import com.wildlifedrone.missioncontrol.dji.MissionExecutor
import com.wildlifedrone.missioncontrol.network.Mission
import com.wildlifedrone.missioncontrol.network.MissionControllerApi
import com.wildlifedrone.missioncontrol.network.MissionStatusUpdate
import com.wildlifedrone.missioncontrol.network.TelemetryPayload
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/**
 * MissionPollingService.kt
 * ---------------------------
 * Foreground service (recommended for anything doing background network +
 * hardware work on modern Android) that:
 *   1. Waits until the DJI aircraft is connected and registered.
 *   2. Polls GET /api/missions/pending on a fixed interval.
 *   3. When a mission is returned, hands it to MissionExecutor and reports
 *      status/telemetry updates back to the Mission Controller as they occur.
 *   4. Refuses to poll for/accept a new mission while one is already running
 *      -- mirrors config.ONE_ACTIVE_MISSION_AT_A_TIME on the server, but as
 *      a second independent safeguard on the aircraft side.
 *
 * Wire this up from MainActivity with:
 *   val intent = Intent(this, MissionPollingService::class.java)
 *   ContextCompat.startForegroundService(this, intent)
 *
 * You'll also need a basic foreground-service notification (Android
 * requires one) -- see MainActivity.kt for a minimal example.
 */
class MissionPollingService : Service() {

    companion object {
        private const val TAG = "MissionPollingService"
        private const val POLL_INTERVAL_MS = 5_000L

        // Point this at your Mission Controller's actual address.
        private const val MISSION_CONTROLLER_BASE_URL = "http://192.168.1.50:8000/"
    }

    private val serviceScope = CoroutineScope(Dispatchers.IO + Job())
    private lateinit var api: MissionControllerApi
    private lateinit var djiRegistrationManager: DjiRegistrationManager

    @Volatile
    private var missionInProgress = false

    override fun onCreate() {
        super.onCreate()
        startForeground(1, buildNotification())

        api = MissionControllerApi.create(MISSION_CONTROLLER_BASE_URL)
        djiRegistrationManager = DjiRegistrationManager(applicationContext)

        djiRegistrationManager.initialize(
            onReady = {
                Log.i(TAG, "DJI SDK ready -- starting mission polling loop.")
                startPollingLoop()
            },
            onError = { message ->
                Log.e(TAG, "DJI SDK not ready, polling will not start: $message")
            },
        )
    }

    /**
     * Android requires a foreground service to post a notification within
     * seconds of starting, or the OS kills it. The notification channel
     * itself is created in MainActivity before this service is started.
     */
    private fun buildNotification(): Notification {
        val channelId = "mission_polling_service"
        return NotificationCompat.Builder(this, channelId)
            .setContentTitle("Wildlife Drone Monitoring")
            .setContentText("Watching for detection-triggered survey missions")
            .setSmallIcon(android.R.drawable.ic_menu_compass)
            .setOngoing(true)
            .build()
    }

    override fun onBind(intent: Intent?): IBinder? = null

    private fun startPollingLoop() {
        serviceScope.launch {
            while (true) {
                if (!missionInProgress && djiRegistrationManager.isReady()) {
                    pollForMission()
                }
                delay(POLL_INTERVAL_MS)
            }
        }
    }

    private suspend fun pollForMission() {
        try {
            val response = api.getPendingMission()

            if (!response.isSuccessful) {
                // A 404 here just means "nothing pending right now" -- the
                // normal, expected case on most polls. Only log unexpected
                // status codes to avoid spamming logs every 5 seconds.
                if (response.code() != 404) {
                    Log.w(TAG, "Unexpected response polling for mission: ${response.code()}")
                }
                return
            }

            val mission = response.body() ?: return
            Log.i(TAG, "Received mission ${mission.id} with ${mission.waypoints.size} waypoints.")
            runMission(mission)
        } catch (e: Exception) {
            // Network hiccups are expected in the field -- log and retry on
            // the next poll rather than crashing the service.
            Log.e(TAG, "Failed to poll for pending mission", e)
        }
    }

    private suspend fun runMission(mission: Mission) {
        missionInProgress = true

        val executor = MissionExecutor(
            onStatusChange = { status, notes ->
                serviceScope.launch { reportStatus(mission.id, status, notes) }
            },
            onTelemetry = { lat, lon, alt, batteryPct, status ->
                serviceScope.launch { reportTelemetry(mission.id, lat, lon, alt, batteryPct, status) }
            },
        )

        try {
            executor.execute(mission)
        } finally {
            missionInProgress = false
        }
    }

    private suspend fun reportStatus(missionId: Int, status: String, notes: String?) {
        try {
            api.updateMissionStatus(missionId, MissionStatusUpdate(status = status, result_notes = notes))
        } catch (e: Exception) {
            Log.e(TAG, "Failed to report status '$status' for mission $missionId", e)
        }
    }

    private suspend fun reportTelemetry(
        missionId: Int,
        lat: Double?,
        lon: Double?,
        alt: Double?,
        batteryPct: Double?,
        status: String?,
    ) {
        try {
            api.postTelemetry(
                missionId,
                TelemetryPayload(latitude = lat, longitude = lon, altitude_m = alt,
                    battery_percent = batteryPct, status = status),
            )
        } catch (e: Exception) {
            // Telemetry is best-effort -- a dropped point shouldn't abort
            // the mission, so we just log and keep flying.
            Log.w(TAG, "Failed to report telemetry for mission $missionId", e)
        }
    }
}
