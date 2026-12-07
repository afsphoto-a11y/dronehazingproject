package com.wildlifedrone.missioncontrol.network

import okhttp3.OkHttpClient
import retrofit2.Response
import retrofit2.Retrofit
import retrofit2.converter.gson.GsonConverterFactory
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.Path
import java.util.concurrent.TimeUnit

// Field names must match mission_controller/schemas.py exactly (Gson maps them by name).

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
    val age_s: Double?, // seconds since creation, measured on the Pi's clock
)

data class MissionStatusUpdate(val status: String, val result_notes: String? = null)

data class TelemetryPayload(
    val latitude: Double?,
    val longitude: Double?,
    val altitude_m: Double?,
    val battery_percent: Double?,
    val status: String?,
)

data class HomeBody(val lat: Double, val lon: Double, val source: String)

data class HomeResponse(
    val set: Boolean,
    val lat: Double?,
    val lon: Double?,
    val age_minutes: Double?,
    val source: String?,
)

interface MissionControllerApi {

    /** 404 means "nothing pending": the normal case, not an error. */
    @GET("api/missions/pending")
    suspend fun getPendingMission(): Response<Mission>

    @POST("api/missions/{id}/status")
    suspend fun updateMissionStatus(@Path("id") missionId: Int, @Body update: MissionStatusUpdate): Response<Unit>

    @POST("api/missions/{id}/telemetry")
    suspend fun postTelemetry(@Path("id") missionId: Int, @Body telemetry: TelemetryPayload): Response<Unit>

    @GET("api/home")
    suspend fun getHome(): Response<HomeResponse>

    @POST("api/home")
    suspend fun setHome(@Body body: HomeBody): Response<HomeResponse>

    companion object {
        /** baseUrl like "http://192.168.1.50:8000/" (the trailing slash is added if missing). */
        fun create(baseUrl: String): MissionControllerApi {
            val url = if (baseUrl.endsWith("/")) baseUrl else "$baseUrl/"
            val client = OkHttpClient.Builder()
                .connectTimeout(4, TimeUnit.SECONDS)
                .readTimeout(6, TimeUnit.SECONDS)
                .writeTimeout(6, TimeUnit.SECONDS)
                .build()
            return Retrofit.Builder()
                .baseUrl(url)
                .client(client)
                .addConverterFactory(GsonConverterFactory.create())
                .build()
                .create(MissionControllerApi::class.java)
        }
    }
}
