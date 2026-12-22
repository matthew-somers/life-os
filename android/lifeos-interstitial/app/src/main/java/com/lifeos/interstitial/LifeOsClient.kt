package com.lifeos.interstitial

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.net.HttpURLConnection
import java.net.URL

object LifeOsClient {
    suspend fun sync(store: LifeOsStore): Result<InterstitialPayload> = withContext(Dispatchers.IO) {
        runCatching {
            val base = store.serverUrl.trim().trimEnd('/')
            require(base.startsWith("http://") || base.startsWith("https://")) {
                "Server URL must start with http:// or https://"
            }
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
                    error("Server returned HTTP $code")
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
}
