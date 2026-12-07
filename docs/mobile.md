# Mobile notes

## Layout

- `src/app/`: Expo Router screens (`(auth)`, `(app)`, team tabs, task detail).
- `src/db/`: SQLite schema (migrations via `PRAGMA user_version`) and repositories.
- `src/sync/`: pure sync rules (`logic.ts`, unit-tested), the engine, local task actions.
- `src/realtime/`: WebSocket client with ticket auth and `outbox_id` de-duplication.
- `src/location/`, `src/notifications/`: foreground sharing, push and deep links.

## Offline behaviour

- Screens read SQLite first. Every edit writes the task row and an outbox operation in
  one SQLite transaction; nothing waits on the network.
- Each task shows `Pending`, `Synced`, `Conflict` or `Failed`. The header badge shows
  connectivity and the number of queued operations (each edit counts once).
- A conflict panel shows your value and the server value (with its version) and offers
  "Keep mine", "Use theirs" and, for titles, a merged text.

## Push notifications

The backend sends through FCM. Android uses the FCM token from
`getDevicePushTokenAsync()`. iOS returns an APNs token, which FCM cannot address, so iOS
registration is skipped until the Firebase iOS SDK is added. Push needs a development
build and a `google-services.json` (not committed).

## Native Android build on the emulator

Needed for push notifications; everything else also runs in Expo Go. No Android Studio
required.

1. Java 17: `sudo apt install openjdk-17-jdk`.
2. Android SDK command-line tools: unzip "Command line tools only" from
   developer.android.com/studio into `~/Android/Sdk/cmdline-tools/latest`, then add to
   `~/.bashrc`:
   ```bash
   export ANDROID_HOME=$HOME/Android/Sdk
   export PATH=$PATH:$ANDROID_HOME/platform-tools:$ANDROID_HOME/cmdline-tools/latest/bin
   ```
3. Emulator and image (Android 36 with Google APIs, needed for maps and location):
   ```bash
   sdkmanager "platform-tools" "emulator" "system-images;android-36;google_apis;x86_64"
   avdmanager create avd -n outpost -k "system-images;android-36;google_apis;x86_64" -d pixel_6
   emulator -avd outpost -no-boot-anim &
   ```
   On machines with 8 GB of RAM or less, set `hw.ramSize=2048` in
   `~/.android/avd/outpost.avd/config.ini`. Hardware acceleration needs `/dev/kvm`.
4. Build and install (Metro from `npx expo start` must be running, or drop
   `--no-bundler`):
   ```bash
   cd mobile
   EXPO_PUBLIC_API_URL=http://<your-laptop-LAN-IP>:8000 npx expo run:android --no-bundler
   adb reverse tcp:8081 tcp:8081
   ```
   The first build downloads Gradle, the NDK and SDK platforms on its own and is slow;
   later builds are incremental. Only the emulator's CPU architecture is compiled.

Troubleshooting:

- `Downloading ... gradle-*-bin.zip failed: timeout` while `curl` works: the network's
  IPv6 is broken and Java tries it first. Run once with
  `GRADLE_OPTS=-Djava.net.preferIPv4Stack=true` and add
  `org.gradle.jvmargs=-Xmx2048m -XX:MaxMetaspaceSize=512m -Djava.net.preferIPv4Stack=true`
  to `~/.gradle/gradle.properties`.
- Low memory: `org.gradle.workers.max=4` in `~/.gradle/gradle.properties`.
- `ConfigError: ... package.json does not exist`: run Expo commands from `mobile/`.

These settings live in `~/.gradle/`, not in `mobile/android/`, because that folder is
regenerated (and not committed).

## Maps

`react-native-maps` uses Apple Maps on iOS. Android needs a Google Maps API key in
`app.json` under `android.config.googleMaps.apiKey` (restricted to the package name and
SHA-1), then a new development build.
