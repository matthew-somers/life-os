package com.lifeos.interstitial

import android.app.PendingIntent
import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.widget.RemoteViews
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Date
import java.util.Locale

class LifeOsWidgetProvider : AppWidgetProvider() {

    override fun onUpdate(
        context: Context,
        appWidgetManager: AppWidgetManager,
        appWidgetIds: IntArray
    ) {
        for (id in appWidgetIds) {
            updateWidget(context, id, refreshing = false)
        }
        WidgetSyncScheduler.ensurePeriodicSync(context)
        if (LifeOsStore(context).isSignedIn) {
            WidgetSyncScheduler.refreshNow(context)
        }
    }

    override fun onReceive(context: Context, intent: Intent) {
        super.onReceive(context, intent)
        if (intent.action == ACTION_REFRESH_WIDGET) {
            val appWidgetId = intent.getIntExtra(
                AppWidgetManager.EXTRA_APPWIDGET_ID,
                AppWidgetManager.INVALID_APPWIDGET_ID
            )
            if (appWidgetId != AppWidgetManager.INVALID_APPWIDGET_ID) {
                updateWidget(context, appWidgetId, refreshing = true)
                WidgetSyncScheduler.refreshNow(context, appWidgetId)
            } else {
                WidgetSyncScheduler.refreshNow(context)
            }
        }
    }

    override fun onDeleted(context: Context, appWidgetIds: IntArray) {
        val store = LifeOsStore(context)
        for (id in appWidgetIds) {
            store.deleteWidgetState(id)
        }
    }

    override fun onEnabled(context: Context) {
        WidgetSyncScheduler.ensurePeriodicSync(context)
    }

    override fun onDisabled(context: Context) {
        WidgetSyncScheduler.cancelPeriodicSync(context)
    }

    companion object {
        const val ACTION_REFRESH_WIDGET = "com.lifeos.interstitial.ACTION_REFRESH_WIDGET"

        fun getActiveWidgetIds(context: Context): IntArray {
            val mgr = AppWidgetManager.getInstance(context)
            val comp = ComponentName(context, LifeOsWidgetProvider::class.java)
            return mgr.getAppWidgetIds(comp)
        }

        fun updateAllWidgets(context: Context, refreshing: Boolean = false) {
            for (id in getActiveWidgetIds(context)) {
                updateWidget(context, id, refreshing = refreshing)
            }
        }

        fun updateWidget(context: Context, appWidgetId: Int, refreshing: Boolean = false) {
            val store = LifeOsStore(context)
            val config = store.loadWidgetConfig(appWidgetId)
            val payload = store.loadWidgetPayload(appWidgetId)
            val fallbackPayload = store.loadPayload()
            val theme = if (payload != null) {
                resolveWidgetThemeArgb(context, payload.themeMode, payload.darkPalette, payload.lightPalette)
            } else {
                resolveWidgetThemeArgb(
                    context,
                    fallbackPayload.themeMode,
                    fallbackPayload.darkPalette,
                    fallbackPayload.lightPalette
                )
            }

            val views = RemoteViews(context.packageName, R.layout.widget_lifeos_page)

            // Theme colors
            views.setInt(R.id.widget_bg_fill, "setColorFilter", theme.bg)
            views.setInt(R.id.widget_divider_top, "setBackgroundColor", theme.border)
            views.setInt(R.id.widget_divider_bottom, "setBackgroundColor", theme.border)
            views.setTextColor(R.id.widget_title, theme.text)
            views.setTextColor(R.id.widget_subtitle, theme.textMuted)
            views.setTextColor(R.id.widget_empty, theme.textMuted)
            views.setTextColor(R.id.widget_footer, theme.textMuted)
            views.setInt(R.id.widget_config_btn, "setColorFilter", theme.textMuted)
            views.setInt(R.id.widget_refresh_btn, "setColorFilter", theme.accent)

            // Header title & subtitle
            val fallbackTitle = when (config?.pageId) {
                "shopping" -> "Shopping List"
                "personal-tasks" -> "Personal Tasks"
                else -> "Life OS"
            }
            val title = payload?.title?.ifBlank { fallbackTitle } ?: fallbackTitle
            val subtitle = when {
                !store.isSignedIn -> "Sign in inside Life OS app"
                config == null -> "Tap settings to pick a page"
                payload != null && payload.subtitle.isNotBlank() -> payload.subtitle
                else -> "Tap refresh to sync"
            }
            views.setTextViewText(R.id.widget_title, title)
            views.setTextViewText(R.id.widget_subtitle, subtitle)

            // Empty state
            val emptyMessage = when {
                !store.isSignedIn -> "Sign in inside Life OS Interstitial to sync this widget."
                config == null -> "Tap the settings icon to pick a page."
                payload != null -> payload.emptyText
                else -> "Tap refresh to load items."
            }
            views.setTextViewText(R.id.widget_empty, emptyMessage)
            views.setEmptyView(R.id.widget_list, R.id.widget_empty)

            // List adapter
            val serviceIntent = Intent(context, LifeOsWidgetService::class.java).apply {
                putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, appWidgetId)
                data = Uri.parse(toUri(Intent.URI_INTENT_SCHEME))
            }
            @Suppress("DEPRECATION")
            views.setRemoteAdapter(R.id.widget_list, serviceIntent)

            // Open page in browser (or app if not signed in / unconfigured)
            val openIntent = buildOpenIntent(context, store, payload)
            val openPending = PendingIntent.getActivity(
                context,
                30000 + appWidgetId,
                openIntent,
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
            )
            views.setOnClickPendingIntent(R.id.widget_header_text, openPending)
            views.setPendingIntentTemplate(R.id.widget_list, openPending)

            // Configure button
            val configIntent = Intent(context, WidgetConfigActivity::class.java).apply {
                action = AppWidgetManager.ACTION_APPWIDGET_CONFIGURE
                putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, appWidgetId)
                data = Uri.parse("lifeos-widget://config/$appWidgetId")
            }
            val configPending = PendingIntent.getActivity(
                context,
                20000 + appWidgetId,
                configIntent,
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
            )
            views.setOnClickPendingIntent(R.id.widget_config_btn, configPending)

            // Refresh button
            val refreshIntent = Intent(context, LifeOsWidgetProvider::class.java).apply {
                action = ACTION_REFRESH_WIDGET
                putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, appWidgetId)
                data = Uri.parse("lifeos-widget://refresh/$appWidgetId")
            }
            val refreshPending = PendingIntent.getBroadcast(
                context,
                10000 + appWidgetId,
                refreshIntent,
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
            )
            views.setOnClickPendingIntent(R.id.widget_refresh_btn, refreshPending)

            // Footer
            val footer = buildFooterText(store, appWidgetId, refreshing)
            views.setTextViewText(R.id.widget_footer, footer)

            val mgr = AppWidgetManager.getInstance(context)
            mgr.updateAppWidget(appWidgetId, views)
            mgr.notifyAppWidgetViewDataChanged(appWidgetId, R.id.widget_list)
        }

        private fun buildOpenIntent(
            context: Context,
            store: LifeOsStore,
            payload: WidgetPagePayload?
        ): Intent {
            val base = store.serverUrl.trim().trimEnd('/')
            val relUrl = payload?.url?.trim().orEmpty()
            if (store.isSignedIn && relUrl.isNotBlank() &&
                (base.startsWith("http://") || base.startsWith("https://"))
            ) {
                val full = if (relUrl.startsWith("/")) "$base$relUrl" else "$base/$relUrl"
                return Intent(Intent.ACTION_VIEW, Uri.parse(full)).apply {
                    flags = Intent.FLAG_ACTIVITY_NEW_TASK
                }
            }
            return Intent(context, MainActivity::class.java).apply {
                flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP
            }
        }

        private fun buildFooterText(
            store: LifeOsStore,
            appWidgetId: Int,
            refreshing: Boolean
        ): String {
            if (refreshing) return "Refreshing…"
            if (!store.isSignedIn) return "Sign in required · tap header"
            val lastSynced = store.getWidgetLastSyncedMillis(appWidgetId)
            val err = store.getWidgetError(appWidgetId)
            val timeStr = if (lastSynced > 0L) formatSyncedTime(lastSynced) else ""
            return when {
                err.isNotBlank() && timeStr.isNotBlank() -> "Cached $timeStr · offline"
                err.isNotBlank() -> err
                timeStr.isNotBlank() -> "Updated $timeStr"
                else -> "Not synced yet"
            }
        }

        private fun formatSyncedTime(millis: Long): String {
            val nowCal = Calendar.getInstance()
            val syncCal = Calendar.getInstance().apply { timeInMillis = millis }
            val sameDay = nowCal.get(Calendar.YEAR) == syncCal.get(Calendar.YEAR) &&
                nowCal.get(Calendar.DAY_OF_YEAR) == syncCal.get(Calendar.DAY_OF_YEAR)
            val pattern = if (sameDay) "h:mm a" else "MMM d, h:mm a"
            return SimpleDateFormat(pattern, Locale.getDefault()).format(Date(millis))
        }
    }
}
