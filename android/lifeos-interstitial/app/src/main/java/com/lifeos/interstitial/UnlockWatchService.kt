package com.lifeos.interstitial

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import android.provider.Settings
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat

class UnlockWatchService : Service() {

    private var unlockReceiver: BroadcastReceiver? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        ensureQuietChannel(this)
        val notif = NotificationCompat.Builder(this, QUIET_CHANNEL_ID)
            .setSmallIcon(android.R.drawable.ic_popup_reminder)
            .setContentTitle("Life OS reminder ready")
            .setContentText("Will appear next time you unlock your phone")
            .setPriority(NotificationCompat.PRIORITY_LOW)
            .setOngoing(true)
            .setSilent(true)
            .build()

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            startForeground(
                SERVICE_NOTIFICATION_ID,
                notif,
                ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE
            )
        } else {
            startForeground(SERVICE_NOTIFICATION_ID, notif)
        }

        // If already unlocked by the time the service starts, deliver immediately.
        if (InterstitialAlarmReceiver.isDeviceUnlocked(this)) {
            deliverQueuedAndStop()
            return START_NOT_STICKY
        }

        if (unlockReceiver == null) {
            val receiver = object : BroadcastReceiver() {
                override fun onReceive(context: Context, intent: Intent?) {
                    if (intent?.action == Intent.ACTION_USER_PRESENT) {
                        deliverQueuedAndStop()
                    }
                }
            }
            unlockReceiver = receiver
            val filter = IntentFilter(Intent.ACTION_USER_PRESENT)
            ContextCompat.registerReceiver(
                this,
                receiver,
                filter,
                ContextCompat.RECEIVER_EXPORTED
            )
        }

        return START_NOT_STICKY
    }

    private fun deliverQueuedAndStop() {
        unregisterSafely()
        val store = LifeOsStore(this)
        val payload = store.loadPayload()
        val idx = store.pendingUnlockIndex
        store.pendingUnlockIndex = -1

        if (idx in payload.messages.indices && store.enabled && payload.enabled) {
            val msg = payload.messages[idx]
            if (Settings.canDrawOverlays(this)) {
                InterstitialAlarmReceiver.launchInterstitial(this, idx)
            } else {
                InterstitialAlarmReceiver.postNotification(this, msg, idx)
            }
        }

        stopForeground(STOP_FOREGROUND_REMOVE)
        stopSelf()
    }

    private fun unregisterSafely() {
        unlockReceiver?.let {
            runCatching { unregisterReceiver(it) }
        }
        unlockReceiver = null
    }

    override fun onDestroy() {
        unregisterSafely()
        super.onDestroy()
    }

    companion object {
        private const val QUIET_CHANNEL_ID = "lifeos_unlock_queue_channel"
        private const val SERVICE_NOTIFICATION_ID = 7403

        fun start(context: Context) {
            val intent = Intent(context, UnlockWatchService::class.java)
            ContextCompat.startForegroundService(context, intent)
        }

        fun stop(context: Context) {
            context.stopService(Intent(context, UnlockWatchService::class.java))
        }

        private fun ensureQuietChannel(context: Context) {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
                val channel = NotificationChannel(
                    QUIET_CHANNEL_ID,
                    "Queued Unlock Reminder",
                    NotificationManager.IMPORTANCE_LOW
                ).apply {
                    description = "Silently waits until your next unlock to display a queued Life OS reminder"
                    setShowBadge(false)
                }
                nm.createNotificationChannel(channel)
            }
        }
    }
}
