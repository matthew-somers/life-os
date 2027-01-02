package com.lifeos.interstitial

import android.appwidget.AppWidgetManager
import android.content.Context
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.Data
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import java.util.concurrent.TimeUnit

class WidgetSyncWorker(
    appContext: Context,
    params: WorkerParameters
) : CoroutineWorker(appContext, params) {

    override suspend fun doWork(): Result {
        val store = LifeOsStore(applicationContext)
        val targetId = inputData.getInt(KEY_WIDGET_ID, AppWidgetManager.INVALID_APPWIDGET_ID)
        val ids = if (targetId != AppWidgetManager.INVALID_APPWIDGET_ID) {
            intArrayOf(targetId)
        } else {
            LifeOsWidgetProvider.getActiveWidgetIds(applicationContext)
        }

        if (ids.isEmpty()) {
            WidgetSyncScheduler.cancelPeriodicSync(applicationContext)
            return Result.success()
        }

        if (store.isSignedIn) {
            LifeOsClient.fetchWidgetCatalog(store)
        }

        for (id in ids) {
            if (store.loadWidgetConfig(id) != null && store.isSignedIn) {
                LifeOsClient.fetchWidgetPage(store, id)
            }
            LifeOsWidgetProvider.updateWidget(applicationContext, id, refreshing = false)
        }

        return Result.success()
    }

    companion object {
        const val KEY_WIDGET_ID = "app_widget_id"
    }
}

object WidgetSyncScheduler {
    private const val PERIODIC_WORK_NAME = "lifeos_widget_periodic_sync"
    private const val IMMEDIATE_WORK_PREFIX = "lifeos_widget_refresh_"

    fun ensurePeriodicSync(context: Context) {
        if (LifeOsWidgetProvider.getActiveWidgetIds(context).isEmpty()) {
            cancelPeriodicSync(context)
            return
        }
        val constraints = Constraints.Builder()
            .setRequiredNetworkType(NetworkType.CONNECTED)
            .build()
        val req = PeriodicWorkRequestBuilder<WidgetSyncWorker>(30, TimeUnit.MINUTES)
            .setConstraints(constraints)
            .build()
        WorkManager.getInstance(context).enqueueUniquePeriodicWork(
            PERIODIC_WORK_NAME,
            ExistingPeriodicWorkPolicy.KEEP,
            req
        )
    }

    fun cancelPeriodicSync(context: Context) {
        WorkManager.getInstance(context).cancelUniqueWork(PERIODIC_WORK_NAME)
    }

    fun refreshNow(context: Context, appWidgetId: Int = AppWidgetManager.INVALID_APPWIDGET_ID) {
        val data = Data.Builder()
            .putInt(WidgetSyncWorker.KEY_WIDGET_ID, appWidgetId)
            .build()
        val req = OneTimeWorkRequestBuilder<WidgetSyncWorker>()
            .setInputData(data)
            .build()
        val workName = if (appWidgetId != AppWidgetManager.INVALID_APPWIDGET_ID) {
            "$IMMEDIATE_WORK_PREFIX$appWidgetId"
        } else {
            "${IMMEDIATE_WORK_PREFIX}all"
        }
        WorkManager.getInstance(context).enqueueUniqueWork(
            workName,
            ExistingWorkPolicy.REPLACE,
            req
        )
    }
}
