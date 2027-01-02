package com.lifeos.interstitial

import android.content.Context
import android.content.res.Configuration
import org.json.JSONArray
import org.json.JSONObject

data class ProfileSummary(
    val id: String,
    val displayName: String,
    val role: String = "adult",
    val hasPin: Boolean = false,
    val accent: String = "accent"
) {
    companion object {
        fun listFromJson(raw: String): List<ProfileSummary> {
            val root = JSONObject(raw)
            val arr = root.optJSONArray("profiles") ?: JSONArray()
            return buildList {
                for (i in 0 until arr.length()) {
                    val obj = arr.optJSONObject(i) ?: continue
                    val id = obj.optString("id", "").trim()
                    if (id.isEmpty()) continue
                    add(
                        ProfileSummary(
                            id = id,
                            displayName = obj.optString("displayName", id).ifBlank { id },
                            role = obj.optString("role", "adult"),
                            hasPin = obj.optBoolean("hasPin", false),
                            accent = obj.optString("accent", "accent")
                        )
                    )
                }
            }
        }
    }
}

data class AuthLoginResult(
    val user: String,
    val displayName: String,
    val sessionToken: String
)

data class WidgetCatalogPage(
    val id: String,
    val title: String,
    val description: String = "",
    val url: String = "/",
    val scope: String = "shared",
    val accent: String = "accent"
)

data class WidgetCatalog(
    val user: String = "",
    val displayName: String = "",
    val householdName: String = "Life OS",
    val themeMode: String = "dark",
    val darkPalette: ThemePalette = InterstitialPayload.DEFAULT_DARK_PALETTE,
    val lightPalette: ThemePalette = InterstitialPayload.DEFAULT_LIGHT_PALETTE,
    val pages: List<WidgetCatalogPage> = emptyList()
) {
    companion object {
        fun fromJson(raw: String): WidgetCatalog {
            val root = JSONObject(raw)
            val themeObj = root.optJSONObject("theme")
            val palettes = themeObj?.optJSONObject("palettes")
            val arr = root.optJSONArray("pages") ?: JSONArray()
            val pages = buildList {
                for (i in 0 until arr.length()) {
                    val p = arr.optJSONObject(i) ?: continue
                    val id = p.optString("id", "").trim()
                    if (id.isEmpty()) continue
                    add(
                        WidgetCatalogPage(
                            id = id,
                            title = p.optString("title", id).ifBlank { id },
                            description = p.optString("description", ""),
                            url = p.optString("url", "/").ifBlank { "/" },
                            scope = p.optString("scope", "shared"),
                            accent = p.optString("accent", "accent")
                        )
                    )
                }
            }
            return WidgetCatalog(
                user = root.optString("user", ""),
                displayName = root.optString("displayName", ""),
                householdName = root.optString("householdName", "Life OS"),
                themeMode = themeObj?.optString("mode", "dark") ?: "dark",
                darkPalette = InterstitialPayload.parsePalette(
                    palettes?.optJSONObject("dark"),
                    InterstitialPayload.DEFAULT_DARK_PALETTE
                ),
                lightPalette = InterstitialPayload.parsePalette(
                    palettes?.optJSONObject("light"),
                    InterstitialPayload.DEFAULT_LIGHT_PALETTE
                ),
                pages = pages
            )
        }
    }
}

data class WidgetConfig(
    val pageId: String,
    val includeDone: Boolean = false
)

data class WidgetItem(
    val id: String,
    val text: String,
    val meta: String = "",
    val note: String = "",
    val checked: Boolean = false,
    val accent: String = "accent"
)

data class WidgetSection(
    val header: String,
    val accent: String = "accent",
    val items: List<WidgetItem> = emptyList()
)

sealed class WidgetRow {
    data class SectionHeader(val text: String, val accent: String) : WidgetRow()
    data class ItemRow(
        val text: String,
        val meta: String,
        val note: String,
        val checked: Boolean,
        val accent: String
    ) : WidgetRow()
}

data class WidgetPagePayload(
    val pageId: String = "",
    val title: String = "Life OS",
    val subtitle: String = "",
    val url: String = "/",
    val accent: String = "accent",
    val emptyText: String = "No items to display.",
    val updatedAt: String = "",
    val themeMode: String = "dark",
    val darkPalette: ThemePalette = InterstitialPayload.DEFAULT_DARK_PALETTE,
    val lightPalette: ThemePalette = InterstitialPayload.DEFAULT_LIGHT_PALETTE,
    val sections: List<WidgetSection> = emptyList()
) {
    fun flattenRows(): List<WidgetRow> = buildList {
        sections.forEach { section ->
            if (section.header.isNotBlank()) {
                add(WidgetRow.SectionHeader(section.header, section.accent))
            }
            section.items.forEach { item ->
                add(
                    WidgetRow.ItemRow(
                        text = item.text,
                        meta = item.meta,
                        note = item.note,
                        checked = item.checked,
                        accent = item.accent
                    )
                )
            }
        }
    }

    companion object {
        fun fromJson(raw: String): WidgetPagePayload {
            val root = JSONObject(raw)
            val themeObj = root.optJSONObject("theme")
            val palettes = themeObj?.optJSONObject("palettes")
            val secArr = root.optJSONArray("sections") ?: JSONArray()
            val sections = buildList {
                for (i in 0 until secArr.length()) {
                    val s = secArr.optJSONObject(i) ?: continue
                    val itemArr = s.optJSONArray("items") ?: JSONArray()
                    val items = buildList {
                        for (j in 0 until itemArr.length()) {
                            val it = itemArr.optJSONObject(j) ?: continue
                            val text = it.optString("text", "").trim()
                            if (text.isEmpty()) continue
                            add(
                                WidgetItem(
                                    id = it.optString("id", "item-$i-$j"),
                                    text = text,
                                    meta = it.optString("meta", "").trim(),
                                    note = it.optString("note", "").trim(),
                                    checked = it.optBoolean("checked", false),
                                    accent = it.optString("accent", "accent")
                                )
                            )
                        }
                    }
                    if (items.isNotEmpty()) {
                        add(
                            WidgetSection(
                                header = s.optString("header", "").trim(),
                                accent = s.optString("accent", "accent"),
                                items = items
                            )
                        )
                    }
                }
            }
            return WidgetPagePayload(
                pageId = root.optString("pageId", ""),
                title = root.optString("title", "Life OS"),
                subtitle = root.optString("subtitle", ""),
                url = root.optString("url", "/").ifBlank { "/" },
                accent = root.optString("accent", "accent"),
                emptyText = root.optString("emptyText", "No items to display."),
                updatedAt = root.optString("updatedAt", ""),
                themeMode = themeObj?.optString("mode", "dark") ?: "dark",
                darkPalette = InterstitialPayload.parsePalette(
                    palettes?.optJSONObject("dark"),
                    InterstitialPayload.DEFAULT_DARK_PALETTE
                ),
                lightPalette = InterstitialPayload.parsePalette(
                    palettes?.optJSONObject("light"),
                    InterstitialPayload.DEFAULT_LIGHT_PALETTE
                ),
                sections = sections
            )
        }
    }
}

data class WidgetThemeArgb(
    val bg: Int,
    val surface: Int,
    val border: Int,
    val text: Int,
    val textMuted: Int,
    val accent: Int,
    val green: Int,
    val yellow: Int,
    val red: Int,
    val purple: Int
) {
    fun accentFor(key: String): Int = when (key.lowercase()) {
        "green" -> green
        "yellow" -> yellow
        "red" -> red
        "purple" -> purple
        "muted" -> textMuted
        else -> accent
    }
}

fun parseHexArgb(hex: String, fallback: Int): Int {
    return runCatching {
        val clean = hex.trim().removePrefix("#")
        val value = clean.toLong(16)
        when (clean.length) {
            6 -> (0xFF000000L or value).toInt()
            8 -> value.toInt()
            else -> fallback
        }
    }.getOrDefault(fallback)
}

fun resolveWidgetThemeArgb(
    context: Context,
    themeMode: String,
    darkPalette: ThemePalette,
    lightPalette: ThemePalette
): WidgetThemeArgb {
    val uiMode = context.resources.configuration.uiMode and Configuration.UI_MODE_NIGHT_MASK
    val systemDark = uiMode == Configuration.UI_MODE_NIGHT_YES
    val useLight = when (themeMode.lowercase()) {
        "light" -> true
        "auto" -> !systemDark
        else -> false
    }
    val p = if (useLight) lightPalette else darkPalette
    return WidgetThemeArgb(
        bg = parseHexArgb(p.bg, 0xFF0D1117.toInt()),
        surface = parseHexArgb(p.surface, 0xFF161B22.toInt()),
        border = parseHexArgb(p.border, 0xFF2D3540.toInt()),
        text = parseHexArgb(p.text, 0xFFE6EDF3.toInt()),
        textMuted = parseHexArgb(p.textMuted, 0xFF8B949E.toInt()),
        accent = parseHexArgb(p.accent, 0xFF58A6FF.toInt()),
        green = parseHexArgb(p.green, 0xFF3FB950.toInt()),
        yellow = parseHexArgb(p.yellow, 0xFFD29922.toInt()),
        red = parseHexArgb(p.red, 0xFFF85149.toInt()),
        purple = parseHexArgb(p.purple, 0xFFA371F7.toInt())
    )
}
