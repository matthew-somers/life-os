package com.lifeos.interstitial

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent?) {
        if (LifeOsStore(context).enabled) {
            InterstitialScheduler.scheduleNext(context)
        }
    }
}
