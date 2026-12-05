#!/usr/bin/env bash
# avdmanager derives its SDK root from its own real installation path.
set -euo pipefail
sdk="${ANDROID_HOME:?}"
test "$sdk" = "$RUNNER_TEMP/mat-android-sdk"
mkdir -p runtime-report
cli="$sdk/cmdline-tools/latest"
if [[ -L "$cli" ]]; then
  real="$(readlink -f "$cli")"
  test -x "$real/bin/avdmanager"
  cp -aL "$real" "$sdk/cmdline-tools/runtime-local"
  rm "$cli"
  mv "$sdk/cmdline-tools/runtime-local" "$cli"
fi
test ! -L "$cli"
test "$(readlink -f "$cli/bin/avdmanager")" = "$cli/bin/avdmanager"
test -f "$sdk/system-images/android-36/google_apis/x86_64/system.img"
export ANDROID_AVD_HOME="$RUNNER_TEMP/mat-avd"
mkdir -p "$ANDROID_AVD_HOME"
printf 'ANDROID_AVD_HOME=%s\n' "$ANDROID_AVD_HOME" >> "$GITHUB_ENV"
"$cli/bin/avdmanager" list target > runtime-report/avd-targets.txt
printf 'no\n' | "$cli/bin/avdmanager" create avd --force --name mat_api36 --package 'system-images;android-36;google_apis;x86_64' --device pixel_6 2>&1 | tee runtime-report/avd-create.log
test -f "$ANDROID_AVD_HOME/mat_api36.avd/config.ini"
grep -F 'image.sysdir.1=system-images/android-36/google_apis/x86_64/' "$ANDROID_AVD_HOME/mat_api36.avd/config.ini"
"$sdk/emulator/emulator" -list-avds | grep -Fx mat_api36
