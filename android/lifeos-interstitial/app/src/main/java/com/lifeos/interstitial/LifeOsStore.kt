package com.lifeos.interstitial

import android.content.Context

class LifeOsStore(context: Context) {
    private val prefs = context.applicationContext.getSharedPreferences("lifeos_interstitial", Context.MODE_PRIVATE)

    var serverUrl: String
        get() = prefs.getString(KEY_SERVER_URL, "http://192.168.1.100:8765") ?: ""
        set(value) = prefs.edit().putString(KEY_SERVER_URL, value.trim().trimEnd('/')).apply()

    var enabled: Boolean
        get() = prefs.getBoolean(KEY_ENABLED, true)
        set(value) = prefs.edit().putBoolean(KEY_ENABLED, value).apply()

    var nextTriggerMillis: Long
        get() = prefs.getLong(KEY_NEXT_TRIGGER, 0L)
        set(value) = prefs.edit().putLong(KEY_NEXT_TRIGGER, value).apply()

    var lastSyncedMillis: Long
        get() = prefs.getLong(KEY_LAST_SYNCED, 0L)
        set(value) = prefs.edit().putLong(KEY_LAST_SYNCED, value).apply()

    var lastIndex: Int
        get() = prefs.getInt(KEY_LAST_INDEX, -1)
        set(value) = prefs.edit().putInt(KEY_LAST_INDEX, value).apply()

    var countPerDayOverride: Int
        get() = prefs.getInt(KEY_COUNT_OVERRIDE, 0)
        set(value) {
            val clean = if (value in 1..24) value else 0
            prefs.edit().putInt(KEY_COUNT_OVERRIDE, clean).apply()
        }

    fun effectiveCountPerDay(payload: InterstitialPayload): Int {
        val ov = countPerDayOverride
        return if (ov in 1..24) ov else payload.schedule.countPerDay.coerceIn(1, 24)
    }

    fun savePayloadJson(rawJson: String) {
        prefs.edit()
            .putString(KEY_PAYLOAD_JSON, rawJson)
            .putLong(KEY_LAST_SYNCED, System.currentTimeMillis())
            .apply()
    }

    fun loadPayload(): InterstitialPayload {
        val raw = prefs.getString(KEY_PAYLOAD_JSON, null) ?: return InterstitialPayload()
        return runCatching { InterstitialPayload.fromJson(raw) }.getOrDefault(InterstitialPayload())
    }

    fun pickNextMessageIndex(size: Int): Int {
        if (size <= 1) return 0
        val prev = lastIndex
        var next = (0 until size).random()
        if (next == prev) {
            next = (prev + 1) % size
        }
        lastIndex = next
        return next
    }

    companion object {
        private const val KEY_SERVER_URL = "server_url"
        private const val KEY_PAYLOAD_JSON = "payload_json"
        private const val KEY_ENABLED = "enabled"
        private const val KEY_NEXT_TRIGGER = "next_trigger_ms"
        private const val KEY_LAST_SYNCED = "last_synced_ms"
        private const val KEY_LAST_INDEX = "last_index"
        private const val KEY_COUNT_OVERRIDE = "count_per_day_override"
    }
}
