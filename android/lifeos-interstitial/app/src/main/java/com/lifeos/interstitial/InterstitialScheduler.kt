package com.lifeos.interstitial

import android.app.AlarmManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Build
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import java.util.Calendar
import java.util.concurrent.TimeUnit
import kotlin.random.Random

object InterstitialScheduler {
    private const val ALARM_REQUEST_CODE = 7401
    private const val SYNC_WORK_NAME = "lifeos_interstitial_periodic_sync"

    fun scheduleNext(context: Context): Long? {
        val store = LifeOsStore(context)
        val payload = store.loadPayload()
        if (!store.enabled || !payload.enabled) {
            cancel(context)
            return null
        }

        val effectiveSchedule = payload.schedule.copy(
            countPerDay = store.effectiveCountPerDay(payload)
        )
        val triggerAt = computeNextTriggerMillis(effectiveSchedule)
        val alarmManager = context.getSystemService(Context.ALARM_SERVICE) as AlarmManager
        val intent = Intent(context, InterstitialAlarmReceiver::class.java)
        val pending = PendingIntent.getBroadcast(
            context,
            ALARM_REQUEST_CODE,
            intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )

        val canExact = Build.VERSION.SDK_INT < Build.VERSION_CODES.S || alarmManager.canScheduleExactAlarms()
        if (canExact) {
            alarmManager.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, triggerAt, pending)
        } else {
            alarmManager.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, triggerAt, pending)
        }

        store.nextTriggerMillis = triggerAt
        ensurePeriodicSync(context)
        return triggerAt
    }

    fun cancel(context: Context) {
        val alarmManager = context.getSystemService(Context.ALARM_SERVICE) as AlarmManager
        val intent = Intent(context, InterstitialAlarmReceiver::class.java)
        val pending = PendingIntent.getBroadcast(
            context,
            ALARM_REQUEST_CODE,
            intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        alarmManager.cancel(pending)
        LifeOsStore(context).nextTriggerMillis = 0L
    }

    fun ensurePeriodicSync(context: Context) {
        val req = PeriodicWorkRequestBuilder<SyncWorker>(6, TimeUnit.HOURS).build()
        WorkManager.getInstance(context).enqueueUniquePeriodicWork(
            SYNC_WORK_NAME,
            ExistingPeriodicWorkPolicy.KEEP,
            req
        )
    }

    private fun computeNextTriggerMillis(schedule: ScheduleConfig): Long {
        val now = System.currentTimeMillis()
        val startHour = schedule.startHour.coerceIn(0, 23)
        val endHour = schedule.endHour.coerceIn(startHour + 1, 24)
        val count = schedule.countPerDay.coerceIn(1, 24)
        val windowMinutes = ((endHour - startHour) * 60).coerceAtLeast(30)
        val slotMinutes = (windowMinutes / count).coerceAtLeast(15)

        val cal = Calendar.getInstance()
        val curMinutes = cal.get(Calendar.HOUR_OF_DAY) * 60 + cal.get(Calendar.MINUTE)
        val startMinutes = startHour * 60
        val endMinutes = endHour * 60

        val nextMinuteOfDay: Int? = if (curMinutes < endMinutes - 5) {
            val base = maxOf(curMinutes, startMinutes)
            val jitter = if (schedule.randomize) {
                val minJ = (slotMinutes * 0.65).toInt().coerceAtLeast(5)
                val maxJ = (slotMinutes * 1.35).toInt().coerceAtLeast(minJ + 1)
                Random.nextInt(from = minJ, until = maxJ)
            } else {
                slotMinutes
            }
            val candidate = if (curMinutes < startMinutes) {
                startMinutes + if (schedule.randomize) Random.nextInt(0, slotMinutes.coerceAtLeast(1)) else 0
            } else {
                base + jitter
            }
            if (candidate < endMinutes) candidate else null
        } else {
            null
        }

        val target = Calendar.getInstance()
        if (nextMinuteOfDay != null) {
            target.set(Calendar.HOUR_OF_DAY, nextMinuteOfDay / 60)
            target.set(Calendar.MINUTE, nextMinuteOfDay % 60)
            target.set(Calendar.SECOND, 0)
            target.set(Calendar.MILLISECOND, 0)
            if (target.timeInMillis <= now + 60_000L) {
                target.timeInMillis = now + 15 * 60_000L
            }
        } else {
            target.add(Calendar.DAY_OF_YEAR, 1)
            val morningOffset = if (schedule.randomize) Random.nextInt(0, slotMinutes.coerceAtMost(60).coerceAtLeast(1)) else 0
            val firstMin = startMinutes + morningOffset
            target.set(Calendar.HOUR_OF_DAY, firstMin / 60)
            target.set(Calendar.MINUTE, firstMin % 60)
            target.set(Calendar.SECOND, 0)
            target.set(Calendar.MILLISECOND, 0)
        }
        return target.timeInMillis
    }
}
