# Life OS Interstitial (Android Companion App)

A lightweight, 100% local-first Android app that syncs with your Life OS server (`/api/interstitial`) and triggers periodic "loading screen" reminders throughout the day — styled automatically with your synced Life OS theme.

## Features
- **Zero-auth LAN/Tailscale sync**: Pulls active shared priorities, steady habits, custom messages, theme mode/colors, and schedule from `GET <server>/api/interstitial`.
- **100% offline cache**: Works all day even when you're away from home Wi-Fi.
- **Automatic daily triggers**: Schedules randomized or evenly spaced interstitials within your active hours (survives reboots via `BOOT_COMPLETED`, and refreshes in the background every 6 hours via `WorkManager`).
- **Synced Life OS theme**: Matches Life OS Dark, Light, or Auto palette dynamically.

## Building the APK

### Option 1: GitHub Actions (No Local Android SDK Needed)
1. Push this repo to GitHub.
2. Open **Actions → Build Android Interstitial APK → Run workflow**.
3. Download the `lifeos-interstitial-debug-apk` artifact and install it on your Android phone.

### Option 2: Android Studio (Local)
1. Open `android/lifeos-interstitial/` in Android Studio.
2. Click **Build → Build Bundle(s) / APK(s) → Build APK(s)**.
3. Install `app/build/outputs/apk/debug/app-debug.apk` on your phone.

## Setup on Phone
1. Open **Life OS Interstitial** on Android.
2. Enter your Life OS server URL (e.g. `http://192.168.1.50:8765` or your Tailscale IP `http://100.x.y.z:8765`).
3. Tap **Allow** for notifications (and optionally allow **Alarms & Reminders** in Android App Info for exact timing).
4. Tap **Sync & Schedule** — and customize your messages/schedule anytime from `http://<your-server>:8765/interstitial.html`.
