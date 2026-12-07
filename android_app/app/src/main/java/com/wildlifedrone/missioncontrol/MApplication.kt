package com.wildlifedrone.missioncontrol

import android.app.Application
import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import android.os.Build
import com.wildlifedrone.missioncontrol.dji.DjiRegistrationManager

class MApplication : Application() {

    override fun attachBaseContext(base: Context?) {
        super.attachBaseContext(base)
        // DJI's SDK must be "installed" here, before ANY other SDK class is touched.
        com.cySdkyc.clx.Helper.install(this)
    }

    override fun onCreate() {
        super.onCreate()

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val channel = NotificationChannel(
                NOTIFICATION_CHANNEL_ID, "Wildlife Drone Mission Service", NotificationManager.IMPORTANCE_LOW,
            )
            getSystemService(NotificationManager::class.java).createNotificationChannel(channel)
        }

        AppState.dji = DjiRegistrationManager(this)
        AppState.dji.initialize()
    }

    companion object {
        const val NOTIFICATION_CHANNEL_ID = "mission_polling_service"
    }
}
