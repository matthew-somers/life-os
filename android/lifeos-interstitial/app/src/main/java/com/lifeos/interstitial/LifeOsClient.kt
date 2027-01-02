package com.lifeos.interstitial

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

object LifeOsClient {
    private fun normalizedBaseUrl(rawUrl: String): String {
        val base = rawUrl.trim().trimEnd('/')
        require(base.startsWith("http://") || base.startsWith("https://")) {
            "Server URL must start with http:// or https://"
        }
        return base
    }

    private fun readErrorBody(conn: HttpURLConnection): String {
        val raw = runCatching {
            conn.errorStream?.bufferedReader()?.use { it.readText() }
        }.getOrNull().orEmpty()
        if (raw.isNotBlank()) {
            val parsed = runCatching { JSONObject(raw).optString("error", "") }.getOrNull()
            if (!parsed.isNullOrBlank()) return parsed
        }
        return "Server returned HTTP ${conn.responseCode}"
    }

    suspend fun sync(store: LifeOsStore): Result<InterstitialPayload> = withContext(Dispatchers.IO) {
        runCatching {
            val base = normalizedBaseUrl(store.serverUrl)
            val url = URL("$base/api/interstitial")
            val conn = (url.openConnection() as HttpURLConnection).apply {
                requestMethod = "GET"
                connectTimeout = 6000
                readTimeout = 6000
                setRequestProperty("Accept", "application/json")
            }
            try {
                val code = conn.responseCode
                if (code !in 200..299) {
                    error(readErrorBody(conn))
                }
                val body = conn.inputStream.bufferedReader().use { it.readText() }
                val parsed = InterstitialPayload.fromJson(body)
                store.savePayloadJson(body)
                parsed
            } finally {
                conn.disconnect()
            }
        }
    }

    suspend fun fetchProfiles(serverUrl: String): Result<List<ProfileSummary>> = withContext(Dispatchers.IO) {
        runCatching {
            val base = normalizedBaseUrl(serverUrl)
            val url = URL("$base/api/auth/profiles")
            val conn = (url.openConnection() as HttpURLConnection).apply {
                requestMethod = "GET"
                connectTimeout = 6000
                readTimeout = 6000
                setRequestProperty("Accept", "application/json")
            }
            try {
                val code = conn.responseCode
                if (code !in 200..299) {
                    error(readErrorBody(conn))
                }
                val body = conn.inputStream.bufferedReader().use { it.readText() }
                ProfileSummary.listFromJson(body)
            } finally {
                conn.disconnect()
            }
        }
    }

    suspend fun login(store: LifeOsStore, profileId: String, pin: String): Result<AuthLoginResult> =
        withContext(Dispatchers.IO) {
            runCatching {
                val base = normalizedBaseUrl(store.serverUrl)
                val url = URL("$base/api/auth/login")
                val reqPayload = JSONObject()
                    .put("profile", profileId.trim().lowercase())
                    .put("pin", pin.trim())
                    .put("includeToken", true)
                    .toString()
                val conn = (url.openConnection() as HttpURLConnection).apply {
                    requestMethod = "POST"
                    connectTimeout = 6000
                    readTimeout = 6000
                    doOutput = true
                    setRequestProperty("Accept", "application/json")
                    setRequestProperty("Content-Type", "application/json; charset=utf-8")
                }
                try {
                    conn.outputStream.use { it.write(reqPayload.toByteArray(Charsets.UTF_8)) }
                    val code = conn.responseCode
                    if (code !in 200..299) {
                        error(readErrorBody(conn))
                    }
                    val body = conn.inputStream.bufferedReader().use { it.readText() }
                    val obj = JSONObject(body)
                    val token = obj.optString("sessionToken", "").trim()
                    require(token.isNotEmpty()) { "Server did not return a session token" }
                    val user = obj.optString("user", profileId).trim()
                    val displayName = obj.optString("displayName", user).ifBlank { user }
                    store.saveSession(user, displayName, token)
                    AuthLoginResult(user = user, displayName = displayName, sessionToken = token)
                } finally {
                    conn.disconnect()
                }
            }
        }

    suspend fun fetchWidgetCatalog(store: LifeOsStore): Result<WidgetCatalog> = withContext(Dispatchers.IO) {
        runCatching {
            val token = store.sessionToken
            require(token.isNotBlank()) { "Sign in to load widget pages" }
            val base = normalizedBaseUrl(store.serverUrl)
            val url = URL("$base/api/widgets/catalog")
            val conn = (url.openConnection() as HttpURLConnection).apply {
                requestMethod = "GET"
                connectTimeout = 6000
                readTimeout = 6000
                setRequestProperty("Accept", "application/json")
                setRequestProperty("Authorization", "Bearer $token")
            }
            try {
                val code = conn.responseCode
                if (code == 401) {
                    error("Sign in expired — re-authenticate in Life OS app")
                }
                if (code !in 200..299) {
                    error(readErrorBody(conn))
                }
                val body = conn.inputStream.bufferedReader().use { it.readText() }
                val parsed = WidgetCatalog.fromJson(body)
                store.saveWidgetCatalogJson(body)
                parsed
            } finally {
                conn.disconnect()
            }
        }
    }

    suspend fun fetchWidgetPage(store: LifeOsStore, appWidgetId: Int): Result<WidgetPagePayload> =
        withContext(Dispatchers.IO) {
            val config = store.loadWidgetConfig(appWidgetId)
                ?: return@withContext Result.failure(IllegalStateException("Widget not configured"))
            val res = runCatching {
                val token = store.sessionToken
                require(token.isNotBlank()) { "Sign in in Life OS app" }
                val base = normalizedBaseUrl(store.serverUrl)
                val includeFlag = if (config.includeDone) "1" else "0"
                val url = URL("$base/api/widgets/${config.pageId}?includeDone=$includeFlag")
                val conn = (url.openConnection() as HttpURLConnection).apply {
                    requestMethod = "GET"
                    connectTimeout = 6000
                    readTimeout = 6000
                    setRequestProperty("Accept", "application/json")
                    setRequestProperty("Authorization", "Bearer $token")
                }
                try {
                    val code = conn.responseCode
                    if (code == 401) {
                        error("Sign in required")
                    }
                    if (code !in 200..299) {
                        error(readErrorBody(conn))
                    }
                    val body = conn.inputStream.bufferedReader().use { it.readText() }
                    val parsed = WidgetPagePayload.fromJson(body)
                    store.saveWidgetPayloadJson(appWidgetId, body)
                    parsed
                } finally {
                    conn.disconnect()
                }
            }
            res.onFailure { err ->
                store.saveWidgetError(appWidgetId, err.message ?: "Offline")
            }
            res
        }
}
