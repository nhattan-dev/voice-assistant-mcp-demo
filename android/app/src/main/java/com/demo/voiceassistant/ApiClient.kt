package com.demo.voiceassistant

import com.google.gson.Gson
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.util.concurrent.TimeUnit

class ApiClient {

    private val client = OkHttpClient.Builder()
        .connectTimeout(60, TimeUnit.SECONDS)
        .readTimeout(90, TimeUnit.SECONDS)  // cold-start Render có thể mất ~30s
        .build()

    private val gson = Gson()
    private val jsonType = "application/json; charset=utf-8".toMediaType()

    private data class CommandRequest(val text: String, val session_id: String)
    private data class CommandResponse(val speech: String, val session_id: String)

    suspend fun command(text: String, sessionId: String): String = withContext(Dispatchers.IO) {
        val body = gson.toJson(CommandRequest(text, sessionId)).toRequestBody(jsonType)
        val request = Request.Builder()
            .url("${Config.GATEWAY_URL}/command")
            .addHeader("X-Auth-Token", Config.AUTH_TOKEN)
            .post(body)
            .build()

        val response = client.newCall(request).execute()
        if (!response.isSuccessful) {
            val errorBody = response.body?.string() ?: ""
            throw Exception("HTTP ${response.code}: $errorBody")
        }
        val responseBody = response.body?.string() ?: throw Exception("Empty response")
        gson.fromJson(responseBody, CommandResponse::class.java).speech
    }
}
