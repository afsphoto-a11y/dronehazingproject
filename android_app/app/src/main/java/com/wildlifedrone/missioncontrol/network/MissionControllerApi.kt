package com.wildlifedrone.missioncontrol.network

import retrofit2.Response
import retrofit2.Retrofit
import retrofit2.converter.gson.GsonConverterFactory
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.Path

/**
 * ApiModels.kt / MissionControllerApi.kt
 * ----------------------------------------
 * Retrofit interface + data classes mirroring the Mission Controller's
 * FastAPI schemas (see mission_controller/schemas.py on the Python side).
 * Keeping the field names identical between Kotlin and Pydantic is what
 * lets Gson (de)serialize between them with zero custom mapping code.
 *
 * Dependency (add to app/build.gradle):
 *   implementation("com.squareup.retrofit2:retrofit:2.11.0")
 *   implementation("com.squareup.retrofit2:converter-gson:2.11.0")
 *   implementation("com.squareup.okhttp3:logging-interceptor:4.12.0")
 */

// ---------------------------------------------------------------------------
// Data classes -- must match mission_controller/schemas.py field-for-field
// ---------------------------------------------------------------------------

data class Waypoint(
    val sequence: Int,
    val latitude: Double,
    val longitude: Double,
    val altitude_m: Double,
    val action: String, // "fly" | "capture_photo" | "return_to_home" | "land"
)

data class Mission(
    val id: Int,
    val detection_id: Int,
    val status: String,
    val home_lat: Double,
    val home_lon: Double,
    val altitude_m: Double,
    val waypoints: List<Waypoint>,
    val estimated_duration_s: Double,
    val created_at: String,
    val dispatched_at: String?,
    val completed_at: String?,
    val result_notes: String?,
)

data class MissionStatusUpdate(
    val status: String, // dispatched | in_progress | completed | aborted | failed
    val result_notes: String? = null,
)

data class TelemetryPayload(
    val latitude: Double?,
    val longitude: Double?,
    val altitude_m: Double?,
    val battery_percent: Double?,
    val status: String?,
)

// ---------------------------------------------------------------------------
// Retrofit service interface
// ---------------------------------------------------------------------------

interface MissionControllerApi {

    /** Polls for the next mission to fly. Mission Controller returns 404 (Response.isSuccessful == false)
     *  when there's nothing pending -- callers should treat that as "no work right now", not an error. */
    @GET("/api/missions/pending")
    suspend fun getPendingMission(): Response<Mission>

    @GET("/api/missions/{id}")
    suspend fun getMission(@Path("id") missionId: Int): Response<Mission>

    @POST("/api/missions/{id}/status")
    suspend fun updateMissionStatus(
        @Path("id") missionId: Int,
        @Body update: MissionStatusUpdate,
    ): Response<Unit>

    @POST("/api/missions/{id}/telemetry")
    suspend fun postTelemetry(
        @Path("id") missionId: Int,
        @Body telemetry: TelemetryPayload,
    ): Response<Unit>

    companion object {
        /**
         * Builds the Retrofit client. `baseUrl` should point at the Raspberry
         * Pi / laptop running the Mission Controller, e.g.
         * "http://192.168.1.50:8000/" -- the Android device and the Mission
         * Controller need to be on the same local network (or reachable via
         * whatever networking you set up between them).
         */
        fun create(baseUrl: String): MissionControllerApi {
            val retrofit = Retrofit.Builder()
                .baseUrl(baseUrl)
                .addConverterFactory(GsonConverterFactory.create())
                .build()
            return retrofit.create(MissionControllerApi::class.java)
        }
    }
}
