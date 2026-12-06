package com.wildlifedrone.missioncontrol

import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Intent
import android.os.Build
import android.os.Bundle
import androidx.appcompat.app.AppCompatActivity
import androidx.core.app.ActivityCompat
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat
import com.wildlifedrone.missioncontrol.service.MissionPollingService

/**
 * MainActivity.kt
 * -----------------
 * Minimal entry point: requests the permissions the DJI SDK and background
 * service need, creates the notification channel required for a foreground
 * service, and starts MissionPollingService.
 *
 * This intentionally has almost no UI -- in a real deployment you'd likely
 * want a status screen (aircraft connected? current mission? battery?),
 * but that's presentation logic layered on top of what's already wired up
 * here, not core to the architecture.
 */
class MainActivity : AppCompatActivity() {

    companion object {
        private const val NOTIFICATION_CHANNEL_ID = "mission_polling_service"
        private const val REQUIRED_PERMISSIONS = arrayOf(
            android.Manifest.permission.ACCESS_FINE_LOCATION,
            android.Manifest.permission.ACCESS_COARSE_LOCATION,
            android.Manifest.permission.INTERNET,
            android.Manifest.permission.READ_EXTERNAL_STORAGE,
            android.Manifest.permission.WRITE_EXTERNAL_STORAGE,
        )
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // No setContentView() -- see class docstring. Add a layout here if
        // you build out a status UI.

        requestRequiredPermissions()
        createNotificationChannelIfNeeded()
        startMissionPollingService()
    }

    private fun requestRequiredPermissions() {
        val missing = REQUIRED_PERMISSIONS.filter {
            ContextCompat.checkSelfPermission(this, it) != android.content.pm.PackageManager.PERMISSION_GRANTED
        }
        if (missing.isNotEmpty()) {
            ActivityCompat.requestPermissions(this, missing.toTypedArray(), 100)
        }
    }

    private fun createNotificationChannelIfNeeded() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val channel = NotificationChannel(
                NOTIFICATION_CHANNEL_ID,
                "Wildlife Drone Mission Service",
                NotificationManager.IMPORTANCE_LOW,
            )
            val manager = getSystemService(NotificationManager::class.java)
            manager.createNotificationChannel(channel)
        }
    }

    private fun startMissionPollingService() {
        val intent = Intent(this, MissionPollingService::class.java)
        ContextCompat.startForegroundService(this, intent)
    }
}
