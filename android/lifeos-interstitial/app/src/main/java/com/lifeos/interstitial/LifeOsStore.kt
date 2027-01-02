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

    var lastShownId: String
        get() = prefs.getString(KEY_LAST_SHOWN_ID, "") ?: ""
        set(value) = prefs.edit().putString(KEY_LAST_SHOWN_ID, value).apply()

    private fun loadSeenIds(): MutableSet<String> {
        return (prefs.getStringSet(KEY_SEEN_IDS, emptySet()) ?: emptySet()).toMutableSet()
    }

    private fun saveSeenState(seenIds: Set<String>, lastId: String) {
        prefs.edit()
            .putStringSet(KEY_SEEN_IDS, HashSet(seenIds))
            .putString(KEY_LAST_SHOWN_ID, lastId)
            .apply()
    }

    var countPerDayOverride: Int
        get() = prefs.getInt(KEY_COUNT_OVERRIDE, 0)
        set(value) {
            val clean = if (value in 1..24) value else 0
            prefs.edit().putInt(KEY_COUNT_OVERRIDE, clean).apply()
        }

    var popUpOverApps: Boolean
        get() = prefs.getBoolean(KEY_POPUP_OVER_APPS, false)
        set(value) = prefs.edit().putBoolean(KEY_POPUP_OVER_APPS, value).apply()

    var queueForNextUnlock: Boolean
        get() = prefs.getBoolean(KEY_QUEUE_FOR_UNLOCK, false)
        set(value) = prefs.edit().putBoolean(KEY_QUEUE_FOR_UNLOCK, value).apply()

    var pendingUnlockIndex: Int
        get() = prefs.getInt(KEY_PENDING_UNLOCK_INDEX, -1)
        set(value) = prefs.edit().putInt(KEY_PENDING_UNLOCK_INDEX, value).apply()

    var sessionToken: String
        get() = prefs.getString(KEY_SESSION_TOKEN, "") ?: ""
        set(value) = prefs.edit().putString(KEY_SESSION_TOKEN, value.trim()).apply()

    var signedInUserId: String
        get() = prefs.getString(KEY_SIGNED_IN_USER, "") ?: ""
        set(value) = prefs.edit().putString(KEY_SIGNED_IN_USER, value.trim()).apply()

    var signedInDisplayName: String
        get() = prefs.getString(KEY_SIGNED_IN_DISPLAY_NAME, "") ?: ""
        set(value) = prefs.edit().putString(KEY_SIGNED_IN_DISPLAY_NAME, value.trim()).apply()

    val isSignedIn: Boolean
        get() = sessionToken.isNotBlank() && signedInUserId.isNotBlank()

    fun saveSession(userId: String, displayName: String, token: String) {
        prefs.edit()
            .putString(KEY_SIGNED_IN_USER, userId.trim())
            .putString(KEY_SIGNED_IN_DISPLAY_NAME, displayName.trim())
            .putString(KEY_SESSION_TOKEN, token.trim())
            .apply()
    }

    fun clearSession() {
        prefs.edit()
            .remove(KEY_SIGNED_IN_USER)
            .remove(KEY_SIGNED_IN_DISPLAY_NAME)
            .remove(KEY_SESSION_TOKEN)
            .remove(KEY_WIDGET_CATALOG_JSON)
            .apply()
    }

    fun saveWidgetCatalogJson(rawJson: String) {
        prefs.edit().putString(KEY_WIDGET_CATALOG_JSON, rawJson).apply()
    }

    fun loadWidgetCatalog(): WidgetCatalog? {
        val raw = prefs.getString(KEY_WIDGET_CATALOG_JSON, null) ?: return null
        return runCatching { WidgetCatalog.fromJson(raw) }.getOrNull()
    }

    fun saveWidgetConfig(appWidgetId: Int, config: WidgetConfig) {
        prefs.edit()
            .putString("$KEY_WIDGET_PAGE_PREFIX$appWidgetId", config.pageId.trim())
            .putBoolean("$KEY_WIDGET_DONE_PREFIX$appWidgetId", config.includeDone)
            .apply()
    }

    fun loadWidgetConfig(appWidgetId: Int): WidgetConfig? {
        val pageId = prefs.getString("$KEY_WIDGET_PAGE_PREFIX$appWidgetId", null)?.trim()
        if (pageId.isNullOrEmpty()) return null
        val includeDone = prefs.getBoolean("$KEY_WIDGET_DONE_PREFIX$appWidgetId", false)
        return WidgetConfig(pageId = pageId, includeDone = includeDone)
    }

    fun saveWidgetPayloadJson(appWidgetId: Int, rawJson: String) {
        prefs.edit()
            .putString("$KEY_WIDGET_PAYLOAD_PREFIX$appWidgetId", rawJson)
            .putLong("$KEY_WIDGET_SYNCED_PREFIX$appWidgetId", System.currentTimeMillis())
            .remove("$KEY_WIDGET_ERROR_PREFIX$appWidgetId")
            .apply()
    }

    fun loadWidgetPayload(appWidgetId: Int): WidgetPagePayload? {
        val raw = prefs.getString("$KEY_WIDGET_PAYLOAD_PREFIX$appWidgetId", null) ?: return null
        return runCatching { WidgetPagePayload.fromJson(raw) }.getOrNull()
    }

    fun getWidgetLastSyncedMillis(appWidgetId: Int): Long {
        return prefs.getLong("$KEY_WIDGET_SYNCED_PREFIX$appWidgetId", 0L)
    }

    fun saveWidgetError(appWidgetId: Int, message: String?) {
        val editor = prefs.edit()
        if (message.isNullOrBlank()) {
            editor.remove("$KEY_WIDGET_ERROR_PREFIX$appWidgetId")
        } else {
            editor.putString("$KEY_WIDGET_ERROR_PREFIX$appWidgetId", message.trim())
        }
        editor.apply()
    }

    fun getWidgetError(appWidgetId: Int): String {
        return prefs.getString("$KEY_WIDGET_ERROR_PREFIX$appWidgetId", "") ?: ""
    }

    fun deleteWidgetState(appWidgetId: Int) {
        prefs.edit()
            .remove("$KEY_WIDGET_PAGE_PREFIX$appWidgetId")
            .remove("$KEY_WIDGET_DONE_PREFIX$appWidgetId")
            .remove("$KEY_WIDGET_PAYLOAD_PREFIX$appWidgetId")
            .remove("$KEY_WIDGET_SYNCED_PREFIX$appWidgetId")
            .remove("$KEY_WIDGET_ERROR_PREFIX$appWidgetId")
            .apply()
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

    fun pickNextMessageIndex(messages: List<InterstitialMessage>): Int {
        if (messages.isEmpty()) return 0
        if (messages.size == 1) {
            val onlyId = messages[0].id
            saveSeenState(setOf(onlyId), onlyId)
            return 0
        }

        val currentIds = messages.map { it.id }.toSet()
        val seen = loadSeenIds()
        seen.retainAll(currentIds)

        val unseenIndices = messages.indices.filter { messages[it].id !in seen }
        val chosenIdx = if (unseenIndices.isNotEmpty()) {
            // Show unseen tips first (including any newly synced tips after a completed cycle).
            unseenIndices.random()
        } else {
            // Every current tip has been seen; start a fresh random cycle without an immediate back-to-back repeat.
            seen.clear()
            val prevId = lastShownId
            val candidates = messages.indices.filter { messages[it].id != prevId }.ifEmpty { messages.indices.toList() }
            candidates.random()
        }

        val chosenId = messages[chosenIdx].id
        seen.add(chosenId)
        saveSeenState(seen, chosenId)
        return chosenIdx
    }

    companion object {
        private const val KEY_SERVER_URL = "server_url"
        private const val KEY_PAYLOAD_JSON = "payload_json"
        private const val KEY_ENABLED = "enabled"
        private const val KEY_NEXT_TRIGGER = "next_trigger_ms"
        private const val KEY_LAST_SYNCED = "last_synced_ms"
        private const val KEY_SEEN_IDS = "seen_tip_ids"
        private const val KEY_LAST_SHOWN_ID = "last_shown_tip_id"
        private const val KEY_COUNT_OVERRIDE = "count_per_day_override"
        private const val KEY_POPUP_OVER_APPS = "popup_over_apps"
        private const val KEY_QUEUE_FOR_UNLOCK = "queue_for_unlock"
        private const val KEY_PENDING_UNLOCK_INDEX = "pending_unlock_index"
        private const val KEY_SESSION_TOKEN = "session_token"
        private const val KEY_SIGNED_IN_USER = "signed_in_user"
        private const val KEY_SIGNED_IN_DISPLAY_NAME = "signed_in_display_name"
        private const val KEY_WIDGET_CATALOG_JSON = "widget_catalog_json"
        private const val KEY_WIDGET_PAGE_PREFIX = "widget_page_"
        private const val KEY_WIDGET_DONE_PREFIX = "widget_done_"
        private const val KEY_WIDGET_PAYLOAD_PREFIX = "widget_payload_"
        private const val KEY_WIDGET_SYNCED_PREFIX = "widget_synced_ms_"
        private const val KEY_WIDGET_ERROR_PREFIX = "widget_error_"
    }
}
