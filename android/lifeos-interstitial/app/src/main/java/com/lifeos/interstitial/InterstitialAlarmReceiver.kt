package com.lifeos.interstitial

import android.Manifest
import android.app.KeyguardManager
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.PowerManager
import android.provider.Settings
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat

class InterstitialAlarmReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent?) {
        val store = LifeOsStore(context)
        val payload = store.loadPayload()
        if (!store.enabled || !payload.enabled) return

        val idx = store.pickNextMessageIndex(payload.messages.size)
        val msg = payload.messages.getOrNull(idx) ?: return

        ensureChannel(context)

        val unlocked = isDeviceUnlocked(context)
        val canOverlay = Settings.canDrawOverlays(context)

        when {
            !unlocked && store.queueForNextUnlock -> {
                store.pendingUnlockIndex = idx
                val started = runCatching { UnlockWatchService.start(context) }.isSuccess
                if (!started) {
                    store.pendingUnlockIndex = -1
                    postNotification(context, msg, idx)
                }
            }

            unlocked && store.popUpOverApps && canOverlay -> {
                launchInterstitial(context, idx)
            }

            else -> {
                postNotification(context, msg, idx)
            }
        }

        // Schedule the next trigger automatically
        InterstitialScheduler.scheduleNext(context)
    }

    companion object {
        const val CHANNEL_ID = "lifeos_interstitial_channel"
        const val NOTIFICATION_ID = 7402

        fun isDeviceUnlocked(context: Context): Boolean {
            val pm = context.getSystemService(Context.POWER_SERVICE) as PowerManager
            val km = context.getSystemService(Context.KEYGUARD_SERVICE) as KeyguardManager
            return pm.isInteractive && !km.isKeyguardLocked
        }

        fun launchInterstitial(context: Context, idx: Int) {
            val intent = Intent(context, InterstitialActivity::class.java).apply {
                flags = Intent.FLAG_ACTIVITY_NEW_TASK or
                    Intent.FLAG_ACTIVITY_CLEAR_TOP or
                    Intent.FLAG_ACTIVITY_EXCLUDE_FROM_RECENTS
                putExtra(InterstitialActivity.EXTRA_INDEX, idx)
            }
            context.startActivity(intent)
        }

        fun postNotification(context: Context, msg: InterstitialMessage, idx: Int) {
            ensureChannel(context)
            val fullScreenIntent = Intent(context, InterstitialActivity::class.java).apply {
                flags = Intent.FLAG_ACTIVITY_NEW_TASK or
                    Intent.FLAG_ACTIVITY_CLEAR_TOP or
                    Intent.FLAG_ACTIVITY_EXCLUDE_FROM_RECENTS
                putExtra(InterstitialActivity.EXTRA_INDEX, idx)
            }
            val fullScreenPending = PendingIntent.getActivity(
                context,
                8801,
                fullScreenIntent,
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
            )

            val notification = NotificationCompat.Builder(context, CHANNEL_ID)
                .setSmallIcon(android.R.drawable.ic_popup_reminder)
                .setContentTitle("${msg.category}: ${msg.title}")
                .setContentText(msg.body)
                .setStyle(NotificationCompat.BigTextStyle().bigText(msg.body))
                .setPriority(NotificationCompat.PRIORITY_HIGH)
                .setCategory(NotificationCompat.CATEGORY_REMINDER)
                .setAutoCancel(true)
                .setContentIntent(fullScreenPending)
                .setFullScreenIntent(fullScreenPending, true)
                .build()

            val canNotify = Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU ||
                ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED
            if (canNotify) {
                NotificationManagerCompat.from(context).notify(NOTIFICATION_ID, notification)
            }
        }

        fun ensureChannel(context: Context) {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
                val channel = NotificationChannel(
                    CHANNEL_ID,
                    "Life OS Interstitials",
                    NotificationManager.IMPORTANCE_HIGH
                ).apply {
                    description = "Periodic loading-screen reminders synced from Life OS goals"
                }
                nm.createNotificationChannel(channel)
            }
        }
    }
}
