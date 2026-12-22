package com.lifeos.interstitial

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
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
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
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
    var nextTriggerMs by remember { mutableLongStateOf(store.nextTriggerMillis) }
    var statusText by remember { mutableStateOf("Ready to sync with Life OS") }
    var syncing by remember { mutableStateOf(false) }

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
                        Column {
                            Text("Automatic Daily Triggers", color = colors.text, fontWeight = FontWeight.SemiBold, fontSize = 14.sp)
                            val sched = payload.schedule
                            Text(
                                "${sched.countPerDay}x/day • ${sched.startHour}:00–${sched.endHour}:00 • ${if (sched.randomize) "Randomized" else "Evenly spaced"}",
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
                                    InterstitialScheduler.cancel(context)
                                    0L
                                }
                            }
                        )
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
                                        nextTriggerMs = if (store.enabled) {
                                            InterstitialScheduler.scheduleNext(context) ?: 0L
                                        } else {
                                            0L
                                        }
                                        statusText = "Synced ${fresh.messages.size} tips (theme: ${fresh.themeMode})"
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
