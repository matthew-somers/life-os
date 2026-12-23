package com.lifeos.interstitial

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent?) {
        val store = LifeOsStore(context)
        store.pendingUnlockIndex = -1
        if (store.enabled) {
            InterstitialScheduler.scheduleNext(context)
        }
    }
}
