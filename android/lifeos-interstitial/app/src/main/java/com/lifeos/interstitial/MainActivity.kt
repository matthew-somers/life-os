package com.lifeos.interstitial

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalLifecycleOwner
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import kotlin.math.roundToInt
import kotlinx.coroutines.launch
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        InterstitialAlarmReceiver.ensureChannel(this)
        setContent {
            MainSetupScreen(
                onPreview = {
                    startActivity(Intent(this, InterstitialActivity::class.java))
                }
            )
        }
    }
}

@Composable
fun MainSetupScreen(onPreview: () -> Unit) {
    val context = LocalContext.current
    val store = remember { LifeOsStore(context) }
    val scope = rememberCoroutineScope()

    var payload by remember { mutableStateOf(store.loadPayload()) }
    var serverUrl by remember { mutableStateOf(store.serverUrl) }
    var enabled by remember { mutableStateOf(store.enabled) }
    var popUpOverApps by remember { mutableStateOf(store.popUpOverApps) }
    var queueForNextUnlock by remember { mutableStateOf(store.queueForNextUnlock) }
    var canDrawOverlays by remember { mutableStateOf(Settings.canDrawOverlays(context)) }
    var activeWidgetCount by remember { mutableIntStateOf(LifeOsWidgetProvider.getActiveWidgetIds(context).size) }
    var countPerDay by remember { mutableIntStateOf(store.effectiveCountPerDay(payload)) }
    var hasLocalOverride by remember { mutableStateOf(store.countPerDayOverride in 1..24) }
    var nextTriggerMs by remember { mutableLongStateOf(store.nextTriggerMillis) }
    var statusText by remember { mutableStateOf("Ready to sync with Life OS") }
    var syncing by remember { mutableStateOf(false) }

    val lifecycleOwner = LocalLifecycleOwner.current
    DisposableEffect(lifecycleOwner) {
        val observer = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_RESUME) {
                canDrawOverlays = Settings.canDrawOverlays(context)
                activeWidgetCount = LifeOsWidgetProvider.getActiveWidgetIds(context).size
            }
        }
        lifecycleOwner.lifecycle.addObserver(observer)
        onDispose { lifecycleOwner.lifecycle.removeObserver(observer) }
    }

    fun applyFrequency(newCount: Int, isOverride: Boolean = true) {
        val clamped = newCount.coerceIn(1, 24)
        countPerDay = clamped
        store.countPerDayOverride = if (isOverride) clamped else 0
        hasLocalOverride = isOverride
        if (enabled) {
            nextTriggerMs = InterstitialScheduler.scheduleNext(context) ?: 0L
        }
        statusText = "Updated frequency to ${clamped}x/day"
    }

    val colors = rememberLifeOsColors(payload)

    val notifPermissionLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.RequestPermission()
    ) { granted ->
        statusText = if (granted) "Notification permission granted" else "Enable notifications so interstitials can trigger"
    }

    val needsNotifPerm = Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
        ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED

    val fmt = remember { SimpleDateFormat("EEE h:mm a", Locale.getDefault()) }

    LazyColumn(
        modifier = Modifier
            .fillMaxSize()
            .background(colors.bg)
            .safeDrawingPadding()
            .padding(horizontal = 18.dp, vertical = 16.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp)
    ) {
        item {
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(
                    text = "LIFE OS INTERSTITIAL",
                    color = colors.accent,
                    fontSize = 11.sp,
                    fontFamily = FontFamily.Monospace,
                    fontWeight = FontWeight.Bold
                )
                Text(
                    text = payload.householdName,
                    color = colors.text,
                    fontSize = 24.sp,
                    fontWeight = FontWeight.Bold
                )
                Text(
                    text = "Automatic daily loading-screen tips synced from your Life OS goals.",
                    color = colors.textMuted,
                    fontSize = 13.sp
                )
            }
        }

        if (needsNotifPerm) {
            item {
                Surface(
                    shape = RoundedCornerShape(12.dp),
                    color = colors.yellow.copy(alpha = 0.14f),
                    border = BorderStroke(1.dp, colors.yellow.copy(alpha = 0.4f))
                ) {
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(12.dp),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Text(
                            text = "Allow notifications for scheduled interstitials",
                            color = colors.text,
                            fontSize = 12.5.sp,
                            modifier = Modifier.weight(1f)
                        )
                        Button(
                            onClick = { notifPermissionLauncher.launch(Manifest.permission.POST_NOTIFICATIONS) },
                            colors = ButtonDefaults.buttonColors(containerColor = colors.yellow, contentColor = Color.Black)
                        ) {
                            Text("Allow", fontSize = 12.sp)
                        }
                    }
                }
            }
        }

        item {
            Surface(
                shape = RoundedCornerShape(14.dp),
                color = colors.surface,
                border = BorderStroke(1.dp, colors.border)
            ) {
                Column(
                    modifier = Modifier.padding(16.dp),
                    verticalArrangement = Arrangement.spacedBy(12.dp)
                ) {
                    OutlinedTextField(
                        value = serverUrl,
                        onValueChange = { serverUrl = it },
                        label = { Text("Life OS Server URL (LAN or Tailscale)") },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                        colors = OutlinedTextFieldDefaults.colors(
                            focusedTextColor = colors.text,
                            unfocusedTextColor = colors.text,
                            focusedBorderColor = colors.accent,
                            unfocusedBorderColor = colors.border,
                            focusedLabelColor = colors.accent,
                            unfocusedLabelColor = colors.textMuted
                        )
                    )

                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Column(modifier = Modifier.weight(1f)) {
                            Text("Automatic Daily Triggers", color = colors.text, fontWeight = FontWeight.SemiBold, fontSize = 14.sp)
                            val sched = payload.schedule
                            val windowMin = ((sched.endHour - sched.startHour).coerceAtLeast(1) * 60)
                            val avgMin = (windowMin / countPerDay.coerceAtLeast(1)).coerceAtLeast(15)
                            val intervalText = if (avgMin >= 60) {
                                if (avgMin % 60 == 0) "${avgMin / 60}h" else String.format(Locale.US, "%.1fh", avgMin / 60.0)
                            } else {
                                "${avgMin}m"
                            }
                            Text(
                                "${countPerDay}x/day (~every $intervalText) • ${sched.startHour}:00–${sched.endHour}:00",
                                color = colors.textMuted,
                                fontSize = 12.sp
                            )
                        }
                        Switch(
                            checked = enabled,
                            onCheckedChange = { checked ->
                                enabled = checked
                                store.enabled = checked
                                    nextTriggerMs = if (checked) {
                                    InterstitialScheduler.scheduleNext(context) ?: 0L
                                } else {
                                    UnlockWatchService.stop(context)
                                    store.pendingUnlockIndex = -1
                                    InterstitialScheduler.cancel(context)
                                    0L
                                }
                            }
                        )
                    }

                    Surface(
                        shape = RoundedCornerShape(10.dp),
                        color = colors.surface2,
                        border = BorderStroke(1.dp, colors.border)
                    ) {
                        Column(
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(12.dp),
                            verticalArrangement = Arrangement.spacedBy(8.dp)
                        ) {
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.SpaceBetween,
                                verticalAlignment = Alignment.CenterVertically
                            ) {
                                Text(
                                    text = "Triggers Per Day",
                                    color = colors.textMuted,
                                    fontSize = 12.sp,
                                    fontWeight = FontWeight.Medium
                                )
                                Row(
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                                ) {
                                    if (hasLocalOverride && countPerDay != payload.schedule.countPerDay) {
                                        TextButton(
                                            onClick = { applyFrequency(payload.schedule.countPerDay, isOverride = false) },
                                            contentPadding = PaddingValues(horizontal = 6.dp, vertical = 0.dp),
                                            modifier = Modifier.height(24.dp)
                                        ) {
                                            Text(
                                                "Reset (${payload.schedule.countPerDay}x)",
                                                color = colors.textMuted,
                                                fontSize = 11.sp
                                            )
                                        }
                                    }
                                    Text(
                                        text = "${countPerDay}x / day",
                                        color = colors.accent,
                                        fontSize = 13.sp,
                                        fontFamily = FontFamily.Monospace,
                                        fontWeight = FontWeight.Bold
                                    )
                                }
                            }

                            Slider(
                                value = countPerDay.toFloat(),
                                onValueChange = { countPerDay = it.roundToInt().coerceIn(1, 24) },
                                onValueChangeFinished = { applyFrequency(countPerDay, isOverride = true) },
                                valueRange = 1f..24f,
                                steps = 22,
                                colors = SliderDefaults.colors(
                                    thumbColor = colors.accent,
                                    activeTrackColor = colors.accent,
                                    inactiveTrackColor = colors.border
                                )
                            )

                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.spacedBy(6.dp)
                            ) {
                                listOf(2, 4, 6, 8, 12).forEach { preset ->
                                    val selected = countPerDay == preset
                                    OutlinedButton(
                                        onClick = { applyFrequency(preset, isOverride = true) },
                                        modifier = Modifier
                                            .weight(1f)
                                            .height(32.dp),
                                        contentPadding = PaddingValues(0.dp),
                                        border = BorderStroke(1.dp, if (selected) colors.accent else colors.border),
                                        colors = ButtonDefaults.outlinedButtonColors(
                                            containerColor = if (selected) colors.accent.copy(alpha = 0.16f) else Color.Transparent,
                                            contentColor = if (selected) colors.accent else colors.textMuted
                                        )
                                    ) {
                                        Text("${preset}x", fontSize = 11.5.sp, fontFamily = FontFamily.Monospace)
                                    }
                                }
                            }
                        }
                    }

                    Surface(
                        shape = RoundedCornerShape(10.dp),
                        color = colors.surface2,
                        border = BorderStroke(1.dp, colors.border)
                    ) {
                        Column(
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(12.dp),
                            verticalArrangement = Arrangement.spacedBy(10.dp)
                        ) {
                            Text(
                                text = "POP-UP BEHAVIOR (OPTIONAL)",
                                color = colors.textMuted,
                                fontSize = 11.sp,
                                fontFamily = FontFamily.Monospace,
                                fontWeight = FontWeight.Bold
                            )

                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.SpaceBetween,
                                verticalAlignment = Alignment.CenterVertically
                            ) {
                                Column(modifier = Modifier.weight(1f).padding(end = 8.dp)) {
                                    Text(
                                        text = "Pop up while using phone",
                                        color = colors.text,
                                        fontSize = 13.5.sp,
                                        fontWeight = FontWeight.Medium
                                    )
                                    Text(
                                        text = "Open full-screen over other apps when unlocked",
                                        color = colors.textMuted,
                                        fontSize = 11.5.sp
                                    )
                                }
                                Switch(
                                    checked = popUpOverApps,
                                    onCheckedChange = { checked ->
                                        popUpOverApps = checked
                                        store.popUpOverApps = checked
                                    }
                                )
                            }

                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.SpaceBetween,
                                verticalAlignment = Alignment.CenterVertically
                            ) {
                                Column(modifier = Modifier.weight(1f).padding(end = 8.dp)) {
                                    Text(
                                        text = "Queue for next unlock",
                                        color = colors.text,
                                        fontSize = 13.5.sp,
                                        fontWeight = FontWeight.Medium
                                    )
                                    Text(
                                        text = "If locked when triggered, show right when you unlock",
                                        color = colors.textMuted,
                                        fontSize = 11.5.sp
                                    )
                                }
                                Switch(
                                    checked = queueForNextUnlock,
                                    onCheckedChange = { checked ->
                                        queueForNextUnlock = checked
                                        store.queueForNextUnlock = checked
                                        if (!checked) {
                                            UnlockWatchService.stop(context)
                                            store.pendingUnlockIndex = -1
                                        }
                                    }
                                )
                            }

                            if ((popUpOverApps || queueForNextUnlock) && !canDrawOverlays) {
                                Surface(
                                    shape = RoundedCornerShape(8.dp),
                                    color = colors.yellow.copy(alpha = 0.14f),
                                    border = BorderStroke(1.dp, colors.yellow.copy(alpha = 0.4f))
                                ) {
                                    Row(
                                        modifier = Modifier
                                            .fillMaxWidth()
                                            .padding(10.dp),
                                        horizontalArrangement = Arrangement.SpaceBetween,
                                        verticalAlignment = Alignment.CenterVertically
                                    ) {
                                        Text(
                                            text = "Allow \"Display over other apps\" for full-screen pop-ups",
                                            color = colors.text,
                                            fontSize = 11.5.sp,
                                            modifier = Modifier.weight(1f).padding(end = 8.dp)
                                        )
                                        Button(
                                            onClick = {
                                                val intent = Intent(
                                                    Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                                                    Uri.parse("package:${context.packageName}")
                                                )
                                                context.startActivity(intent)
                                            },
                                            colors = ButtonDefaults.buttonColors(
                                                containerColor = colors.yellow,
                                                contentColor = Color.Black
                                            ),
                                            contentPadding = PaddingValues(horizontal = 10.dp, vertical = 4.dp)
                                        ) {
                                            Text("Grant", fontSize = 11.5.sp)
                                        }
                                    }
                                }
                            }
                        }
                    }

                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(10.dp)
                    ) {
                        Button(
                            onClick = {
                                store.serverUrl = serverUrl
                                syncing = true
                                statusText = "Syncing with Life OS…"
                                scope.launch {
                                    val res = LifeOsClient.sync(store)
                                    syncing = false
                                    res.onSuccess { fresh ->
                                        payload = fresh
                                        countPerDay = store.effectiveCountPerDay(fresh)
                                        hasLocalOverride = store.countPerDayOverride in 1..24
                                        nextTriggerMs = if (store.enabled) {
                                            InterstitialScheduler.scheduleNext(context) ?: 0L
                                        } else {
                                            0L
                                        }
                                        statusText = "Synced ${fresh.messages.size} tips (theme: ${fresh.themeMode})"
                                        if (store.isSignedIn && LifeOsWidgetProvider.getActiveWidgetIds(context).isNotEmpty()) {
                                            WidgetSyncScheduler.refreshNow(context)
                                        }
                                    }.onFailure { err ->
                                        statusText = "Sync failed: ${err.message}"
                                    }
                                }
                            },
                            enabled = !syncing,
                            modifier = Modifier.weight(1f),
                            colors = ButtonDefaults.buttonColors(containerColor = colors.accent, contentColor = Color.White)
                        ) {
                            Text(if (syncing) "Syncing…" else "Sync & Schedule")
                        }

                        OutlinedButton(
                            onClick = onPreview,
                            modifier = Modifier.weight(1f),
                            border = BorderStroke(1.dp, colors.border),
                            colors = ButtonDefaults.outlinedButtonColors(contentColor = colors.text)
                        ) {
                            Text("Preview Now")
                        }
                    }

                    Text(
                        text = buildString {
                            append(statusText)
                            if (nextTriggerMs > 0L) {
                                append("\nNext scheduled: ${fmt.format(Date(nextTriggerMs))}")
                            }
                        },
                        color = colors.textMuted,
                        fontSize = 12.sp,
                        fontFamily = FontFamily.Monospace
                    )
                }
            }
        }

        item {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text(
                    text = "HOME SCREEN WIDGETS ($activeWidgetCount ACTIVE)",
                    color = colors.textMuted,
                    fontSize = 11.sp,
                    fontFamily = FontFamily.Monospace,
                    fontWeight = FontWeight.Bold
                )
                WidgetAuthCard(
                    store = store,
                    colors = colors,
                    serverUrl = serverUrl,
                    onSignedIn = {
                        LifeOsWidgetProvider.updateAllWidgets(context, refreshing = true)
                        WidgetSyncScheduler.ensurePeriodicSync(context)
                        WidgetSyncScheduler.refreshNow(context)
                        statusText = "Signed in for widgets as ${it.displayName}"
                    },
                    onSignedOut = {
                        LifeOsWidgetProvider.updateAllWidgets(context, refreshing = false)
                        statusText = "Signed out of widget account"
                    }
                )
                Surface(
                    shape = RoundedCornerShape(12.dp),
                    color = colors.surface,
                    border = BorderStroke(1.dp, colors.border)
                ) {
                    Column(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(14.dp),
                        verticalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        Text(
                            text = "Add a read-only Shopping List or Personal Tasks widget by long-pressing your Android home screen → Widgets → Life OS Interstitial.",
                            color = colors.textMuted,
                            fontSize = 12.sp
                        )
                        if (activeWidgetCount > 0 && store.isSignedIn) {
                            OutlinedButton(
                                onClick = {
                                    LifeOsWidgetProvider.updateAllWidgets(context, refreshing = true)
                                    WidgetSyncScheduler.refreshNow(context)
                                    statusText = "Refreshing $activeWidgetCount widget(s)…"
                                },
                                border = BorderStroke(1.dp, colors.border),
                                colors = ButtonDefaults.outlinedButtonColors(contentColor = colors.text)
                            ) {
                                Text("Refresh All Widgets", fontSize = 12.sp)
                            }
                        }
                    }
                }
            }
        }

        item {
            Text(
                text = "SYNCED TIPS (${payload.messages.size})",
                color = colors.textMuted,
                fontSize = 11.sp,
                fontFamily = FontFamily.Monospace,
                fontWeight = FontWeight.Bold
            )
        }

        items(payload.messages) { msg ->
            val accent = colors.accentFor(msg.color)
            Surface(
                shape = RoundedCornerShape(12.dp),
                color = colors.surface,
                border = BorderStroke(1.dp, colors.border)
            ) {
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(14.dp),
                    verticalArrangement = Arrangement.spacedBy(4.dp)
                ) {
                    Text(
                        text = msg.category.uppercase(),
                        color = accent,
                        fontSize = 10.5.sp,
                        fontFamily = FontFamily.Monospace,
                        fontWeight = FontWeight.Bold
                    )
                    Text(
                        text = msg.title,
                        color = colors.text,
                        fontSize = 14.5.sp,
                        fontWeight = FontWeight.SemiBold
                    )
                    if (msg.body.isNotBlank()) {
                        Text(
                            text = msg.body,
                            color = colors.textMuted,
                            fontSize = 12.5.sp
                        )
                    }
                }
            }
        }

        item { Spacer(modifier = Modifier.height(16.dp)) }
    }
}
