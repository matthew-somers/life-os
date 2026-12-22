package com.lifeos.interstitial

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

data class LifeOsColors(
    val bg: Color,
    val surface: Color,
    val surface2: Color,
    val border: Color,
    val text: Color,
    val textMuted: Color,
    val accent: Color,
    val green: Color,
    val yellow: Color,
    val red: Color,
    val purple: Color
) {
    fun accentFor(key: String): Color = when (key.lowercase()) {
        "green" -> green
        "yellow" -> yellow
        "red" -> red
        "purple" -> purple
        else -> accent
    }
}

fun parseHexColor(hex: String, fallback: Long): Color {
    return runCatching {
        val clean = hex.trim().removePrefix("#")
        val value = clean.toLong(16)
        when (clean.length) {
            6 -> Color(0xFF000000 or value)
            8 -> Color(value)
            else -> Color(fallback)
        }
    }.getOrDefault(Color(fallback))
}

@Composable
fun rememberLifeOsColors(payload: InterstitialPayload): LifeOsColors {
    val systemDark = isSystemInDarkTheme()
    val useLight = when (payload.themeMode.lowercase()) {
        "light" -> true
        "auto" -> !systemDark
        else -> false
    }
    val p = if (useLight) payload.lightPalette else payload.darkPalette
    return LifeOsColors(
        bg = parseHexColor(p.bg, 0xFF0D1117),
        surface = parseHexColor(p.surface, 0xFF161B22),
        surface2 = parseHexColor(p.surface2, 0xFF1F2630),
        border = parseHexColor(p.border, 0xFF2D3540),
        text = parseHexColor(p.text, 0xFFE6EDF3),
        textMuted = parseHexColor(p.textMuted, 0xFF8B949E),
        accent = parseHexColor(p.accent, 0xFF58A6FF),
        green = parseHexColor(p.green, 0xFF3FB950),
        yellow = parseHexColor(p.yellow, 0xFFD29922),
        red = parseHexColor(p.red, 0xFFF85149),
        purple = parseHexColor(p.purple, 0xFFA371F7)
    )
}
