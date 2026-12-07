package com.wildlifedrone.missioncontrol.service

import android.app.Notification
import android.app.Service
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.IBinder
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import com.wildlifedrone.missioncontrol.AppState
import com.wildlifedrone.missioncontrol.MApplication
import com.wildlifedrone.missioncontrol.dji.MissionExecutor
import com.wildlifedrone.missioncontrol.network.Mission
import com.wildlifedrone.missioncontrol.network.MissionControllerApi
import com.wildlifedrone.missioncontrol.network.MissionStatusUpdate
import com.wildlifedrone.missioncontrol.network.TelemetryPayload
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch

/**
 * Foreground service that asks the Pi for work and flies it, but ONLY while the operator has
 * armed autonomous flights in the app. It disarms itself after every mission, so each flight
 * needs a fresh, deliberate "arm".
 */
class MissionPollingService : Service() {

    companion object {
        private const val POLL_INTERVAL_MS = 3_000L
        private const val MAX_MISSION_AGE_S = 600.0     // refuse missions older than 10 minutes
    }

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var api: MissionControllerApi? = null
    private var apiUrl = ""

    override fun onCreate() {
        super.onCreate()
        ServiceCompat.startForeground(this, 1, buildNotification(), ServiceInfo.FOREGROUND_SERVICE_TYPE_LOCATION)
        scope.launch {
            while (isActive) {
                if (AppState.armed && !AppState.missionActive && AppState.dji.isReady()) {
                    pollForMission()
                }
                delay(POLL_INTERVAL_MS)
            }
        }
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int = START_STICKY

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onDestroy() {
        scope.cancel()
        super.onDestroy()
    }

    private fun buildNotification(): Notification =
        NotificationCompat.Builder(this, MApplication.NOTIFICATION_CHANNEL_ID)
            .setContentTitle("Wildlife Drone Mission Control")
            .setContentText("Watching for missions (only flies while armed)")
            .setSmallIcon(android.R.drawable.ic_menu_compass)
            .setOngoing(true)
            .build()

    private fun client(): MissionControllerApi {
        val url = AppState.serverUrl
        if (api == null || url != apiUrl) {
            api = MissionControllerApi.create(url)
            apiUrl = url
        }
        return api!!
    }

    private suspend fun pollForMission() {
        val mission: Mission
        try {
            val response = client().getPendingMission()
            if (!response.isSuccessful) {
                if (response.code() != 404) AppState.log("Unexpected reply polling for missions: ${response.code()}")
                return
            }
            mission = response.body() ?: return
        } catch (e: Exception) {
            AppState.log("Can't reach the Pi: ${e.message}")
            return
        }
        AppState.log("Received mission ${mission.id} (${mission.waypoints.size} waypoints)")
        runMission(mission)
    }

    private suspend fun runMission(mission: Mission) {
        AppState.missionActive = true
        AppState.abortRequested = false
        try {
            val age = mission.age_s
            if (age == null || age > MAX_MISSION_AGE_S) {
                val why = "Mission is too old or its age is unknown (age=${age}s); refusing to fly it"
                AppState.log(why)
                reportStatus(mission.id, "failed", why)
                return
            }
            val executor = MissionExecutor(
                onStatus = { status, notes -> reportStatus(mission.id, status, notes) },
                onTelemetry = { lat, lon, alt, battery, status -> reportTelemetry(mission.id, lat, lon, alt, battery, status) },
            )
            executor.execute(mission)
        } finally {
            AppState.missionActive = false
            AppState.abortRequested = false
            AppState.armed = false
            AppState.log("Mission ${mission.id} finished. DISARMED: arm again for the next flight.")
        }
    }

    /** Status changes are important (a stuck 'in_progress' blocks new missions), so retry a few times. */
    private suspend fun reportStatus(missionId: Int, status: String, notes: String?) {
        repeat(4) { attempt ->
            try {
                val r = client().updateMissionStatus(missionId, MissionStatusUpdate(status, notes))
                if (r.isSuccessful) return
                AppState.log("Status '$status' rejected by the Pi: ${r.code()}")
            } catch (e: Exception) {
                AppState.log("Couldn't report '$status' (try ${attempt + 1}): ${e.message}")
            }
            delay(1_500)
        }
    }

    private suspend fun reportTelemetry(id: Int, lat: Double?, lon: Double?, alt: Double?, battery: Double?, status: String?) {
        try {
            client().postTelemetry(id, TelemetryPayload(lat, lon, alt, battery, status))
        } catch (e: Exception) {
            // best effort
        }
    }
}
