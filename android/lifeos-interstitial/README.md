# Life OS Interstitial (Android Companion App)

A lightweight, 100% local-first Android app that syncs with your Life OS server (`/api/interstitial`) and triggers periodic "loading screen" reminders throughout the day — styled automatically with your synced Life OS theme.

## Features
- **Zero-auth LAN/Tailscale sync**: Pulls active shared priorities, steady habits, custom messages, theme mode/colors, and schedule from `GET <server>/api/interstitial`.
- **100% offline cache**: Works all day even when you're away from home Wi-Fi.
- **Automatic daily triggers**: Schedules randomized or evenly spaced interstitials within your active hours (survives reboots via `BOOT_COMPLETED`, and refreshes in the background every 6 hours via `WorkManager`).
- **Synced Life OS theme**: Matches Life OS Dark, Light, or Auto palette dynamically.
- **Read-only Home Screen Widgets**: Pin configurable, scrollable Life OS page widgets (Shopping List, Personal Tasks) with offline caching, periodic 30-minute background refresh, one-tap manual refresh, and tap-to-open in browser.

## Building the APK

### Option 1: GitHub Actions (No Local Android SDK Needed)
1. Push this repo to GitHub.
2. Open **Actions → Build Android Interstitial APK → Run workflow** (or push a `v*` tag to attach the raw APK to a GitHub Release).
3. Download the APK artifact/release and install it on your Android phone.

#### Recommended: Enable Persistent Release Signing (In-Place Updates & Fewer Play Protect Warnings)
Without a persistent keystore, each GitHub Actions run signs a debug APK with a fresh random key, which prevents in-place updates and triggers Play Protect more often. To sign release APKs with one consistent key:

1. Generate a personal keystore once (keep the `.jks` file outside Git — `*.jks` is gitignored):
   ```bash
   keytool -genkeypair -v -keystore lifeos-release.jks -keyalg RSA -keysize 2048 -validity 10000 -alias lifeos
   base64 -w 0 lifeos-release.jks   # macOS: base64 -i lifeos-release.jks | tr -d '\n'
   ```
2. In your GitHub repo, go to **Settings → Secrets and variables → Actions** and add 4 secrets:
   - `ANDROID_KEYSTORE_BASE64` — the single-line base64 output from step 1
   - `ANDROID_KEYSTORE_PASSWORD` — your keystore password
   - `ANDROID_KEY_ALIAS` — `lifeos` (or whatever alias you chose)
   - `ANDROID_KEY_PASSWORD` — your key password
3. Next time a `v*` tag or workflow runs, GitHub Actions automatically builds a signed release APK (`assembleRelease`) with a monotonic `versionCode` derived from the tag so future releases install cleanly as in-place updates.

### Option 2: Android Studio (Local)
1. Open `android/lifeos-interstitial/` in Android Studio.
2. Click **Build → Build Bundle(s) / APK(s) → Build APK(s)**.
3. Install `app/build/outputs/apk/debug/app-debug.apk` on your phone.

## Setup on Phone
1. Open **Life OS Interstitial** on Android.
2. Enter your Life OS server URL (e.g. `http://192.168.1.50:8765` or your Tailscale IP `http://100.x.y.z:8765`).
3. Tap **Allow** for notifications (and optionally allow **Alarms & Reminders** in Android App Info for exact timing).
4. Tap **Sync & Schedule** — and customize your messages/schedule anytime from `http://<your-server>:8765/interstitial.html`.
