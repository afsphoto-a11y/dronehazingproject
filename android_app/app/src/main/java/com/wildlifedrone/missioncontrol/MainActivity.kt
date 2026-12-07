package com.wildlifedrone.missioncontrol

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.graphics.Typeface
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.text.InputType
import android.view.ViewGroup
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.appcompat.widget.SwitchCompat
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat
import com.wildlifedrone.missioncontrol.dji.DroneState
import com.wildlifedrone.missioncontrol.dji.FlightMath
import com.wildlifedrone.missioncontrol.network.HomeBody
import com.wildlifedrone.missioncontrol.network.MissionControllerApi
import com.wildlifedrone.missioncontrol.service.MissionPollingService
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * The operator screen: link/GPS/battery status, the Pi's address, "set station position from the
 * aircraft's GPS" (use this every time the station is moved), ARM, and ABORT.
 */
class MainActivity : AppCompatActivity() {

    private lateinit var statusView: TextView
    private lateinit var logView: TextView
    private lateinit var urlEdit: EditText
    private lateinit var armSwitch: SwitchCompat

    private val ui = Handler(Looper.getMainLooper())
    private val ioScope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    @Volatile private var serverReachable = false
    @Volatile private var stationSet = false
    @Volatile private var stationLat = Double.NaN
    @Volatile private var stationLon = Double.NaN
    @Volatile private var stationAgeMin = Double.NaN

    private val refreshTask = object : Runnable {
        override fun run() {
            refresh()
            ui.postDelayed(this, 1_000)
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val prefs = getSharedPreferences("wildlife", MODE_PRIVATE)
        AppState.serverUrl = prefs.getString("server_url", AppState.DEFAULT_SERVER_URL) ?: AppState.DEFAULT_SERVER_URL
        buildUi()
        urlEdit.setText(AppState.serverUrl)
        requestPermissionsThenStartService()
        startServerPolling()
    }

    override fun onResume() {
        super.onResume()
        ui.post(refreshTask)
    }

    override fun onPause() {
        ui.removeCallbacks(refreshTask)
        super.onPause()
    }

    override fun onDestroy() {
        ioScope.cancel()
        super.onDestroy()
    }

    // ------------------------------------------------------------------ UI

    private fun dp(v: Int): Int = (v * resources.displayMetrics.density).toInt()

    private fun buildUi() {
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(16), dp(16), dp(16), dp(16))
        }

        statusView = TextView(this).apply { textSize = 15f; typeface = Typeface.MONOSPACE }
        root.addView(statusView)

        urlEdit = EditText(this).apply {
            hint = "Pi address, e.g. http://192.168.1.50:8000/"
            inputType = InputType.TYPE_TEXT_VARIATION_URI
            setSingleLine(true)
        }
        root.addView(urlEdit)

        root.addView(Button(this).apply {
            text = "Save Pi address"
            setOnClickListener { saveServerUrl() }
        })

        root.addView(Button(this).apply {
            text = "Set station position from aircraft GPS"
            setOnClickListener { setStationFromAircraft() }
        })

        armSwitch = SwitchCompat(this).apply {
            text = "ARM autonomous flights (disarms after each flight)"
            textSize = 16f
            setPadding(0, dp(12), 0, dp(12))
            setOnCheckedChangeListener { _, isChecked ->
                if (isChecked) {
                    if (!AppState.armed) confirmArm()
                } else {
                    AppState.armed = false
                }
            }
        }
        root.addView(armSwitch)

        root.addView(Button(this).apply {
            text = "ABORT"
            textSize = 22f
            setBackgroundColor(Color.parseColor("#B00020"))
            setTextColor(Color.WHITE)
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(80))
            setOnClickListener {
                AppState.abortRequested = true
                AppState.armed = false
                AppState.log("ABORT pressed.")
            }
        })

        logView = TextView(this).apply {
            textSize = 12f
            typeface = Typeface.MONOSPACE
            setPadding(0, dp(12), 0, 0)
        }
        root.addView(logView)

        setContentView(ScrollView(this).apply { addView(root) })
    }

    private fun confirmArm() {
        AlertDialog.Builder(this)
            .setTitle("Arm autonomous flight?")
            .setMessage(
                "If a mission arrives, the aircraft will take off and fly by itself.\n\n" +
                    "• Aircraft is at the station position, clear sky, you can see it\n" +
                    "• Camera is in PHOTO mode\n" +
                    "• You are holding the remote controller (its RTH button works at any time)",
            )
            .setPositiveButton("ARM") { _, _ ->
                AppState.abortRequested = false
                AppState.armed = true
                AppState.log("ARMED.")
            }
            .setNegativeButton("Cancel") { _, _ -> armSwitch.isChecked = false }
            .setOnCancelListener { armSwitch.isChecked = false }
            .show()
    }

    private fun saveServerUrl() {
        var url = urlEdit.text.toString().trim()
        if (url.isEmpty()) return
        if (!url.startsWith("http://") && !url.startsWith("https://")) url = "http://$url"
        if (!url.endsWith("/")) url += "/"
        AppState.serverUrl = url
        urlEdit.setText(url)
        getSharedPreferences("wildlife", MODE_PRIVATE).edit().putString("server_url", url).apply()
        toast("Saved: $url")
    }

    private fun toast(msg: String) = Toast.makeText(this, msg, Toast.LENGTH_LONG).show()

    private fun setStationFromAircraft() {
        if (AppState.missionActive || DroneState.isFlying) {
            toast("Not while the aircraft is flying.")
            return
        }
        val problem = DroneState.positionProblem(10)
        if (problem != null) {
            toast("Can't use aircraft GPS: $problem")
            return
        }
        val lat = DroneState.latitude
        val lon = DroneState.longitude
        ioScope.launch {
            val msg = try {
                val r = MissionControllerApi.create(AppState.serverUrl).setHome(HomeBody(lat, lon, "drone_gps"))
                if (r.isSuccessful) {
                    AppState.log("Station position set from aircraft: %.6f, %.6f".format(lat, lon))
                    "Station position saved"
                } else {
                    "The Pi refused it (${r.code()})"
                }
            } catch (e: Exception) {
                "Can't reach the Pi: ${e.message}"
            }
            withContext(Dispatchers.Main) { toast(msg) }
        }
    }

    private fun refresh() {
        if (AppState.armed != armSwitch.isChecked) armSwitch.isChecked = AppState.armed

        val dji = AppState.dji
        val hasPos = !DroneState.latitude.isNaN() && !DroneState.longitude.isNaN()
        val sb = StringBuilder()
        sb.append("DJI:      ").append(dji.statusText).append('\n')
        sb.append("Aircraft: ").append(if (dji.productConnected) "connected" else "NOT connected (plug in the RC by USB)").append('\n')
        sb.append("GPS sats: ").append(DroneState.satellites)
            .append("   Battery: ").append(if (DroneState.batteryPercent >= 0) "${DroneState.batteryPercent}%" else "?")
            .append("   Flying: ").append(if (DroneState.isFlying) "yes" else "no").append('\n')
        sb.append("Pi:       ").append(if (serverReachable) "reachable" else "NOT reachable").append("  (").append(AppState.serverUrl).append(")\n")
        if (stationSet) {
            sb.append("Station:  %.6f, %.6f  (set %s)\n".format(stationLat, stationLon, ageText(stationAgeMin)))
        } else {
            sb.append("Station:  NOT SET: press the button above, or use the Pi's /trigger page\n")
        }
        if (stationSet && hasPos) {
            val d = FlightMath.distanceMeters(DroneState.latitude, DroneState.longitude, stationLat, stationLon)
            sb.append("Aircraft is %.0f m from the station position  %s\n".format(d, if (d <= 20.0) "[OK]" else "[TOO FAR: moved? re-set it]"))
        }
        sb.append('\n')
        sb.append(
            when {
                AppState.missionActive -> "MISSION IN PROGRESS"
                AppState.armed -> "ARMED: waiting for a mission"
                else -> "Disarmed (will not fly)"
            },
        )
        statusView.text = sb.toString()
        logView.text = AppState.logText()
    }

    private fun ageText(min: Double): String = when {
        min.isNaN() -> "?"
        min < 1 -> "just now"
        min < 90 -> "${min.toInt()} min ago"
        else -> "%.1f h ago".format(min / 60.0)
    }

    // ------------------------------------------------------------------ Pi polling for display

    private fun startServerPolling() {
        ioScope.launch {
            while (isActive) {
                try {
                    val r = MissionControllerApi.create(AppState.serverUrl).getHome()
                    val body = r.body()
                    serverReachable = r.isSuccessful
                    if (r.isSuccessful && body != null && body.set && body.lat != null && body.lon != null) {
                        stationSet = true
                        stationLat = body.lat
                        stationLon = body.lon
                        stationAgeMin = body.age_minutes ?: Double.NaN
                    } else {
                        stationSet = false
                    }
                } catch (e: Exception) {
                    serverReachable = false
                }
                delay(5_000)
            }
        }
    }

    // ------------------------------------------------------------------ permissions + service

    private fun requestPermissionsThenStartService() {
        val needed = ArrayList<String>()
        needed.add(Manifest.permission.ACCESS_FINE_LOCATION)
        needed.add(Manifest.permission.ACCESS_COARSE_LOCATION)
        if (Build.VERSION.SDK_INT >= 33) needed.add(Manifest.permission.POST_NOTIFICATIONS)
        val missing = needed.filter { ContextCompat.checkSelfPermission(this, it) != PackageManager.PERMISSION_GRANTED }
        if (missing.isEmpty()) startMissionService() else ActivityCompat.requestPermissions(this, missing.toTypedArray(), 100)
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED) {
            startMissionService()
        } else {
            toast("Location permission is required (the DJI SDK and the mission service need it).")
        }
    }

    private fun startMissionService() {
        ContextCompat.startForegroundService(this, Intent(this, MissionPollingService::class.java))
    }
}
