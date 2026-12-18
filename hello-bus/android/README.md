# Hello Bus Android app

A small Android app (Java, no extra libraries) that opens the Hello Bus customer website full screen.
Booking, PhonePe payment, OTP sign-in and "My tickets" are the website itself, so a change to `web/`
reaches the app without a new APK. The app adds:

- `upi:` links open the phone's UPI app chooser (GPay, PhonePe, Paytm...); `intent:`, `tel:` and WhatsApp links open their apps.
- A Gujarati "no internet" page with a retry button.
- Back button goes back in the site, then closes the app.
- Android 15+ edge-to-edge layout handled; no backups of sign-in data.

## Build

The site address is fixed at build time:

```bash
./gradlew assembleDebug   -PhellobusUrl=https://www.hellobus.in     # test APK (app id com.hellobus.app.debug)
./gradlew assembleRelease bundleRelease -PhellobusUrl=https://www.hellobus.in -PversionCode=2 -PversionName=1.1
```

Without `-PhellobusUrl` the app asks for the address on first start (handy for testing against a
computer on the same Wi-Fi: test builds allow `http://`; release builds allow only `https://`).

On GitHub: Actions → "Hello Bus Android APK" → Run workflow, enter the site address. The APK is in the
run's artifacts. Every push to `hello-bus/android/` also builds a test APK.

## Release signing (for the Play Store)

Create a keystore once on a computer and keep it and its passwords safe: losing it means you can never
update the app on the Play Store.

```bash
keytool -genkeypair -v -keystore hellobus.jks -alias hellobus -keyalg RSA -keysize 4096 -validity 10000
base64 -w0 hellobus.jks     # paste the output into the secret below
```

GitHub repository → Settings → Secrets and variables → Actions:
secrets `HELLOBUS_KEYSTORE_BASE64`, `HELLOBUS_KEYSTORE_PASSWORD`, `HELLOBUS_KEY_ALIAS`, `HELLOBUS_KEY_PASSWORD`,
and optionally the variable `HELLOBUS_SITE_URL`. The workflow then also builds a signed release APK and
the `.aab` the Play Store needs.

The app id `com.hellobus.app` cannot change after the first Play Store upload; change it in
`app/build.gradle` before then if you want a different one.

## Tested

Built with Android Gradle Plugin 8.13 / SDK 36 and checked with Android lint. Not yet run on a phone or
emulator (the build machine has no emulator support).
