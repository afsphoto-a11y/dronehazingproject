# Android / DJI app (flies the Mini 3 Pro)

The Pi decides *when* to fly; this app (on the tablet plugged into the RC-N1 controller) does the flying.
It asks the Pi for a mission every 3 s **only while armed**, checks it is safe, then flies it and reports back.

## Important facts about the Mini 3 Pro
- It has **no built-in waypoint missions** (DJI confirmed). So the app flies the route itself using DJI's
  "virtual stick": it sends speed commands ~10 times a second and steers by the aircraft's GPS.
- The tablet and controller must stay connected the whole flight. If commands stop, the aircraft just hovers.
- You can always take over: **ABORT** button, or the controller's **RTH button** (the DJI flight controller honours it).

## One-time setup
1. Install Android Studio (current stable) and set **Settings > Build Tools > Gradle > Gradle JDK = 17**.
2. At https://developer.dji.com create an app of type **Android** with package name exactly
   `com.wildlifedrone.missioncontrol`, and copy its key.
3. Open the `android_app` folder in Android Studio. Let Gradle sync. Create/edit `android_app/local.properties` and add:
   `AIRCRAFT_API_KEY=your_key_here`  (Android Studio already put `sdk.dir=...` in that file; keep it. The file is git-ignored.)
4. Plug the tablet in with USB debugging on. In *Run > Edit Configurations > Installation options* tick
   **"Always install with package manager"** (DJI's SDK fails to load without it). Press Run.
5. First launch needs internet once so DJI can validate the key (hotspot is fine). Then plug the RC-N1 into the tablet by USB.

## If it doesn't compile
I could not compile this app where it was written (no Android SDK / internet there), so expect to fix a few
DJI API names. Most likely places: `dji/DjiControl.kt`, `dji/DroneState.kt`, `dji/MissionExecutor.kt`
(key names like `KeyStartTakeoff`, `KeyAircraftLocation3D`, `KeyGPSSatelliteCount`). Paste the build error back and it is a one-line fix.
Known issue: DJI SDK 5.13 to 5.17 fails to load on **Android 15** tablets (DJI issue #671). Check the tablet's Android version.

## In the field
1. Put the aircraft on the station, power it on, plug the controller into the tablet, open the app.
2. Wait for: Aircraft connected, GPS sats >= 10, Pi reachable.
3. **Station moved? Press "Set station position from aircraft GPS"** (or enter coordinates on the Pi's `/trigger` page).
   The app refuses to fly if the aircraft is more than 20 m from the saved station position.
4. Put the camera in **Photo** mode (the corner photos fail otherwise; the flight still completes).
5. Flip **ARM**. Start a mission from the Pi's `/trigger` page (or a detection). After the flight it disarms itself.

## Built-in safety checks
Preflight: aircraft connected, >= 10 satellites, battery >= 50%, on the ground, near the station position, mission sane
(altitude 2-30 m, every point within 45 m of the station, ends with landing), mission younger than 10 min.
In flight, any of these aborts it (and sends the aircraft home, or hovers if you pressed ABORT): operator ABORT,
link lost, no position for 5 s, < 6 satellites, battery <= 25%, > 60 m from the station, > 35 m up, > 12 min,
a waypoint not reached in 75 s, or the aircraft not climbing when told to.
