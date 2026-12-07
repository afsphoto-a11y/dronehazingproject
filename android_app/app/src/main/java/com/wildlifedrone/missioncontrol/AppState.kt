package com.wildlifedrone.missioncontrol

import android.util.Log
import com.wildlifedrone.missioncontrol.dji.DjiRegistrationManager
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * Process-wide state shared by the screen, the polling service and the flight code.
 * Everything here is either @Volatile or guarded, because several threads touch it.
 */
object AppState {
    const val DEFAULT_SERVER_URL = "http://192.168.1.50:8000/"

    /** Set once by MApplication before anything else runs. */
    lateinit var dji: DjiRegistrationManager

    /** Autonomous flights only start while this is true. It is switched off after every mission. */
    @Volatile var armed: Boolean = false

    /** Set by the ABORT button; the flight loop checks it every 100 ms. */
    @Volatile var abortRequested: Boolean = false

    @Volatile var missionActive: Boolean = false
    @Volatile var serverUrl: String = DEFAULT_SERVER_URL

    private val lines = ArrayList<String>()

    fun log(message: String) {
        Log.i("WildlifeDrone", message)
        val stamp = SimpleDateFormat("HH:mm:ss", Locale.US).format(Date())
        synchronized(lines) {
            lines.add("$stamp  $message")
            while (lines.size > 80) lines.removeAt(0)
        }
    }

    /** Newest line first. */
    fun logText(): String = synchronized(lines) { lines.takeLast(30).reversed().joinToString("\n") }
}
