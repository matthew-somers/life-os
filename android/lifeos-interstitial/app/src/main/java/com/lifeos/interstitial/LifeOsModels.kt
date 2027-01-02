package com.lifeos.interstitial

import org.json.JSONArray
import org.json.JSONObject

data class InterstitialMessage(
    val id: String,
    val category: String,
    val title: String,
    val body: String,
    val color: String = "accent",
    val source: String = "custom"
)

data class ThemePalette(
    val bg: String,
    val surface: String,
    val surface2: String,
    val border: String,
    val text: String,
    val textMuted: String,
    val accent: String,
    val green: String,
    val yellow: String,
    val red: String,
    val purple: String
)

data class ScheduleConfig(
    val countPerDay: Int = 4,
    val startHour: Int = 7,
    val endHour: Int = 21,
    val randomize: Boolean = true
)

data class InterstitialPayload(
    val householdName: String = "Life OS",
    val updatedAt: String = "",
    val enabled: Boolean = true,
    val currentContext: String = "",
    val themeMode: String = "dark",
    val darkPalette: ThemePalette = DEFAULT_DARK_PALETTE,
    val lightPalette: ThemePalette = DEFAULT_LIGHT_PALETTE,
    val durationSeconds: Int = 8,
    val touchGrassButton: Boolean = false,
    val schedule: ScheduleConfig = ScheduleConfig(),
    val messages: List<InterstitialMessage> = DEFAULT_MESSAGES
) {
    companion object {
        val DEFAULT_DARK_PALETTE = ThemePalette(
            bg = "#0d1117",
            surface = "#161b22",
            surface2 = "#1f2630",
            border = "#2d3540",
            text = "#e6edf3",
            textMuted = "#8b949e",
            accent = "#58a6ff",
            green = "#3fb950",
            yellow = "#d29922",
            red = "#f85149",
            purple = "#a371f7"
        )

        val DEFAULT_LIGHT_PALETTE = ThemePalette(
            bg = "#f6f8fa",
            surface = "#ffffff",
            surface2 = "#f0f3f6",
            border = "#d0d7de",
            text = "#1f2328",
            textMuted = "#57606a",
            accent = "#0969da",
            green = "#1a7f37",
            yellow = "#9a6700",
            red = "#cf222e",
            purple = "#8250df"
        )

        val DEFAULT_MESSAGES = listOf(
            InterstitialMessage(
                id = "generic-good-decisions",
                category = "Mindset",
                title = "Make good decisions",
                body = "Pause for two seconds before reacting or saying yes. Future you is watching.",
                color = "accent",
                source = "generic"
            ),
            InterstitialMessage(
                id = "generic-stick-to-plan",
                category = "Execution",
                title = "Stick to your plan",
                body = "You already decided what matters today. Don't renegotiate with yourself mid-scroll.",
                color = "green",
                source = "generic"
            ),
            InterstitialMessage(
                id = "default-focus",
                category = "Focus",
                title = "Protect your top priorities",
                body = "One meaningful step on what matters today beats ten half-finished distractions.",
                color = "accent"
            ),
            InterstitialMessage(
                id = "default-breath",
                category = "Reset",
                title = "Take one slow breath",
                body = "Drop your shoulders, unclench your jaw, and check in with your actual energy right now.",
                color = "green"
            ),
            InterstitialMessage(
                id = "funny-hydration-buff",
                category = "Loading Tip",
                title = "Hydration buff expired",
                body = "Drinking coffee does not count as water. Your character is currently taking mild dehydration damage.",
                color = "yellow",
                source = "funny"
            ),
            InterstitialMessage(
                id = "funny-side-quest",
                category = "Side Quest",
                title = "Was this a planned quest?",
                body = "If you opened your phone for one thing and forgot what it was, congratulations—you wandered into a side quest.",
                color = "yellow",
                source = "funny"
            ),
            InterstitialMessage(
                id = "funny-shrimp-posture",
                category = "Posture Check",
                title = "De-shrimp your spine",
                body = "Uncurl from the shrimp position immediately. Your future chiropractor will be disappointed.",
                color = "red",
                source = "funny"
            )
        )

        internal fun parsePalette(obj: JSONObject?, fallback: ThemePalette): ThemePalette {
            if (obj == null) return fallback
            return ThemePalette(
                bg = obj.optString("bg", fallback.bg),
                surface = obj.optString("surface", fallback.surface),
                surface2 = obj.optString("surface2", fallback.surface2),
                border = obj.optString("border", fallback.border),
                text = obj.optString("text", fallback.text),
                textMuted = obj.optString("textMuted", fallback.textMuted),
                accent = obj.optString("accent", fallback.accent),
                green = obj.optString("green", fallback.green),
                yellow = obj.optString("yellow", fallback.yellow),
                red = obj.optString("red", fallback.red),
                purple = obj.optString("purple", fallback.purple)
            )
        }

        fun fromJson(raw: String): InterstitialPayload {
            val root = JSONObject(raw)
            val themeObj = root.optJSONObject("theme")
            val palettes = themeObj?.optJSONObject("palettes")
            val schedObj = root.optJSONObject("schedule")
            val msgArr = root.optJSONArray("messages") ?: JSONArray()
            val msgs = buildList {
                for (i in 0 until msgArr.length()) {
                    val m = msgArr.optJSONObject(i) ?: continue
                    val title = m.optString("title", "").trim()
                    val body = m.optString("body", "").trim()
                    if (title.isEmpty() && body.isEmpty()) continue
                    add(
                        InterstitialMessage(
                            id = m.optString("id", "msg-$i"),
                            category = m.optString("category", "Reminder"),
                            title = title,
                            body = body,
                            color = m.optString("color", "accent"),
                            source = m.optString("source", "custom")
                        )
                    )
                }
            }.ifEmpty { DEFAULT_MESSAGES }

            return InterstitialPayload(
                householdName = root.optString("householdName", "Life OS"),
                updatedAt = root.optString("updatedAt", ""),
                enabled = root.optBoolean("enabled", true),
                currentContext = root.optString("currentContext", ""),
                themeMode = themeObj?.optString("mode", "dark") ?: "dark",
                darkPalette = parsePalette(palettes?.optJSONObject("dark"), DEFAULT_DARK_PALETTE),
                lightPalette = parsePalette(palettes?.optJSONObject("light"), DEFAULT_LIGHT_PALETTE),
                durationSeconds = root.optInt("durationSeconds", 8).coerceIn(3, 60),
                touchGrassButton = root.optBoolean("touchGrassButton", false),
                schedule = ScheduleConfig(
                    countPerDay = (schedObj?.optInt("countPerDay", 4) ?: 4).coerceIn(1, 24),
                    startHour = (schedObj?.optInt("startHour", 7) ?: 7).coerceIn(0, 23),
                    endHour = (schedObj?.optInt("endHour", 21) ?: 21).coerceIn(1, 24),
                    randomize = schedObj?.optBoolean("randomize", true) ?: true
                ),
                messages = msgs
            )
        }
    }
}
