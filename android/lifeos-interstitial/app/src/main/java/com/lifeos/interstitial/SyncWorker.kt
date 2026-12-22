package com.lifeos.interstitial

import android.content.Context
import androidx.work.CoroutineWorker
import androidx.work.WorkerParameters

class SyncWorker(
    appContext: Context,
    params: WorkerParameters
) : CoroutineWorker(appContext, params) {

    override suspend fun doWork(): Result {
        val store = LifeOsStore(applicationContext)
        LifeOsClient.sync(store)
        if (store.enabled) {
            InterstitialScheduler.scheduleNext(applicationContext)
        }
        return Result.success()
    }
}
