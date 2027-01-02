package com.lifeos.interstitial

import android.appwidget.AppWidgetManager
import android.content.Context
import android.content.Intent
import android.view.View
import android.widget.RemoteViews
import android.widget.RemoteViewsService
import java.util.Locale

class LifeOsWidgetService : RemoteViewsService() {
    override fun onGetViewFactory(intent: Intent): RemoteViewsFactory {
        val appWidgetId = intent.getIntExtra(
            AppWidgetManager.EXTRA_APPWIDGET_ID,
            AppWidgetManager.INVALID_APPWIDGET_ID
        )
        return LifeOsWidgetFactory(applicationContext, appWidgetId)
    }
}

private class LifeOsWidgetFactory(
    private val context: Context,
    private val appWidgetId: Int
) : RemoteViewsService.RemoteViewsFactory {

    private var rows: List<WidgetRow> = emptyList()
    private var theme: WidgetThemeArgb = resolveWidgetThemeArgb(
        context,
        "dark",
        InterstitialPayload.DEFAULT_DARK_PALETTE,
        InterstitialPayload.DEFAULT_LIGHT_PALETTE
    )

    override fun onCreate() {
        loadFromStore()
    }

    override fun onDataSetChanged() {
        loadFromStore()
    }

    override fun onDestroy() {
        rows = emptyList()
    }

    private fun loadFromStore() {
        val store = LifeOsStore(context)
        val payload = store.loadWidgetPayload(appWidgetId)
        val fallback = store.loadPayload()
        theme = if (payload != null) {
            resolveWidgetThemeArgb(context, payload.themeMode, payload.darkPalette, payload.lightPalette)
        } else {
            resolveWidgetThemeArgb(context, fallback.themeMode, fallback.darkPalette, fallback.lightPalette)
        }
        rows = if (store.isSignedIn && payload != null) {
            payload.flattenRows()
        } else {
            emptyList()
        }
    }

    override fun getCount(): Int = rows.size

    override fun getViewAt(position: Int): RemoteViews {
        val row = rows.getOrNull(position)
            ?: return RemoteViews(context.packageName, R.layout.widget_row_section)

        return when (row) {
            is WidgetRow.SectionHeader -> {
                RemoteViews(context.packageName, R.layout.widget_row_section).apply {
                    setTextViewText(R.id.row_section_title, row.text.uppercase(Locale.getDefault()))
                    setTextColor(R.id.row_section_title, theme.accentFor(row.accent))
                    setOnClickFillInIntent(R.id.row_section_root, Intent())
                }
            }

            is WidgetRow.ItemRow -> {
                RemoteViews(context.packageName, R.layout.widget_row_item).apply {
                    val bullet = if (row.checked) "✓" else "•"
                    val bulletColor = if (row.checked) theme.textMuted else theme.accentFor(row.accent)
                    val textColor = if (row.checked) theme.textMuted else theme.text

                    setTextViewText(R.id.row_item_bullet, bullet)
                    setTextColor(R.id.row_item_bullet, bulletColor)

                    setTextViewText(R.id.row_item_text, row.text)
                    setTextColor(R.id.row_item_text, textColor)

                    if (row.note.isNotBlank()) {
                        setViewVisibility(R.id.row_item_note, View.VISIBLE)
                        setTextViewText(R.id.row_item_note, row.note)
                        setTextColor(R.id.row_item_note, theme.textMuted)
                    } else {
                        setViewVisibility(R.id.row_item_note, View.GONE)
                    }

                    if (row.meta.isNotBlank()) {
                        setViewVisibility(R.id.row_item_meta, View.VISIBLE)
                        setTextViewText(R.id.row_item_meta, row.meta)
                        val metaColor = if (row.checked) {
                            theme.textMuted
                        } else if (row.accent == "red" || row.accent == "yellow") {
                            theme.accentFor(row.accent)
                        } else {
                            theme.textMuted
                        }
                        setTextColor(R.id.row_item_meta, metaColor)
                    } else {
                        setViewVisibility(R.id.row_item_meta, View.GONE)
                    }

                    setOnClickFillInIntent(R.id.row_item_root, Intent())
                }
            }
        }
    }

    override fun getLoadingView(): RemoteViews? = null

    override fun getViewTypeCount(): Int = 2

    override fun getItemId(position: Int): Long = position.toLong()

    override fun hasStableIds(): Boolean = false
}
