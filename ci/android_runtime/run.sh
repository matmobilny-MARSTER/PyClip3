#!/usr/bin/env bash
set -euo pipefail
export PATH="$ANDROID_HOME/platform-tools:$ANDROID_HOME/emulator:$ANDROID_HOME/cmdline-tools/latest/bin:$PATH"
mkdir -p runtime-report
adb start-server
test -r /dev/kvm && test -w /dev/kvm
test -f "${ANDROID_AVD_HOME:?}/mat_api36.avd/config.ini"
emulator -list-avds | grep -Fx mat_api36
emulator -avd mat_api36 -no-window -no-audio -no-boot-anim -no-snapshot -gpu swiftshader_indirect -memory 3072 > runtime-report/emulator.log 2>&1 &
emu=$!
trap 'adb logcat -d > runtime-report/logcat.txt 2>&1 || true; adb shell screencap -p /sdcard/mat-screen.png >/dev/null 2>&1 && adb pull /sdcard/mat-screen.png runtime-report/screen.png >/dev/null 2>&1 || true; kill "$emu" 2>/dev/null || true' EXIT
timeout 240 adb wait-for-device || { tail -100 runtime-report/emulator.log; exit 1; }
for i in $(seq 1 120); do
  if [[ "$(adb shell getprop sys.boot_completed | tr -d '\r')" == 1 ]]; then break; fi
  sleep 2
done
test "$(adb shell getprop sys.boot_completed | tr -d '\r')" = 1
test "$(adb shell getprop ro.build.version.sdk | tr -d '\r')" = 36
adb shell getconf PAGE_SIZE | tr -d '\r' | tee runtime-report/page-size.txt
adb shell input keyevent 82
adb install "$1"
adb logcat -c
adb shell am start -W -n org.matdiagnostic.matobd2/org.kivy.android.PythonActivity | tee runtime-report/launch.txt
 grep -q "Status: ok" runtime-report/launch.txt
for i in $(seq 1 90); do
  adb logcat -d > runtime-report/logcat.txt
  if grep -q MAT_RUNTIME_FAIL runtime-report/logcat.txt; then exit 1; fi
  if grep -q 'MAT_RUNTIME_PASS cases=5' runtime-report/logcat.txt; then
    test "$(grep -c MAT_RUNTIME_CASE_PASS runtime-report/logcat.txt)" -eq 5
    adb shell pidof org.matdiagnostic.matobd2
    exit 0
  fi
  sleep 2
done
exit 1
