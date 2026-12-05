#!/usr/bin/env bash
# Prepare an isolated SDK; do not let Buildozer pick preview build-tools.
set -euo pipefail
mode="${1:-build}"
case "$mode" in build|runtime) ;; *) exit 2 ;; esac
manager="$(command -v sdkmanager || true)"
if [[ -z "$manager" ]]; then
  for candidate in "${ANDROID_HOME:-}" "${ANDROID_SDK_ROOT:-}" /usr/local/lib/android/sdk /opt/android-sdk; do
    [[ -d "$candidate/cmdline-tools" ]] || continue
    manager="$(find -L "$candidate/cmdline-tools" -type f -path '*/bin/sdkmanager' | sort -V | tail -1)"
    [[ -n "$manager" ]] && break
  done
fi
test -n "$manager"
manager="$(readlink -f "$manager")"
test -x "$manager"
cmd_dir="$(dirname "$(dirname "$manager")")"
test -x "$cmd_dir/bin/avdmanager"
sdk="${RUNNER_TEMP:?}/mat-android-sdk"
mkdir -p "$sdk/cmdline-tools"
ln -sfn "$cmd_dir" "$sdk/cmdline-tools/latest"
ln -sfn "$cmd_dir" "$sdk/tools"
export ANDROID_HOME="$sdk" ANDROID_SDK_ROOT="$sdk"
# yes may get SIGPIPE after sdkmanager exits; retain sdkmanager's exit code.
set +o pipefail
yes | "$manager" --sdk_root="$sdk" --licenses > "$RUNNER_TEMP/mat-sdk-licenses.log"
set -o pipefail
packages=('platform-tools' 'platforms;android-36' 'build-tools;36.0.0')
if [[ "$mode" == runtime ]]; then
  packages+=('emulator' 'system-images;android-36;google_apis;x86_64')
fi
for attempt in 1 2 3; do
  if "$manager" --sdk_root="$sdk" --install "${packages[@]}"; then break; fi
  if [[ "$attempt" == 3 ]]; then exit 1; fi
  sleep "$((attempt * 15))"
done
test -x "$sdk/build-tools/36.0.0/aidl"
test -x "$sdk/build-tools/36.0.0/zipalign"
test -f "$sdk/platforms/android-36/android.jar"
test -x "$sdk/platform-tools/adb"
if [[ "$mode" == runtime ]]; then
  test -x "$sdk/emulator/emulator"
  test -f "$sdk/system-images/android-36/google_apis/x86_64/system.img"
fi
# Buildozer 1.6.0 uses tools/bin/sdkmanager, even with recent SDKs.
# Skip its auto-updater; all necessary SDK packages are installed above.
sed -i '/^android.sdk_path =/d; /^android.skip_update =/d' buildozer.spec
sed -i "/^android.api = /a android.sdk_path = $sdk\nandroid.skip_update = True" buildozer.spec
printf 'ANDROID_HOME=%s\nANDROID_SDK_ROOT=%s\n' "$sdk" "$sdk" >> "$GITHUB_ENV"
printf '%s\n' "$sdk/platform-tools" "$sdk/emulator" "$sdk/cmdline-tools/latest/bin" >> "$GITHUB_PATH"
