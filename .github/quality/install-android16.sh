#!/usr/bin/env bash
set -euo pipefail
test "$(adb shell getprop ro.build.version.sdk | tr -d '\r')" = 36
adb shell getprop ro.product.cpu.abilist
mkdir -p build-artifacts
name="MAT-OBD2-live-arm64-${APK_RUN_ID}"
for attempt in $(seq 1 60); do
  if gh run download "$APK_RUN_ID" --name "$name" --dir build-artifacts; then break; fi
  if [ "$attempt" -eq 60 ]; then exit 1; fi
  sleep 15
done
(cd build-artifacts && sha256sum -c SHA256SUMS.txt)
test "$(adb shell getprop ro.build.version.sdk | tr -d '\r')" = 36
adb shell getprop ro.product.cpu.abilist
adb install -t build-artifacts/MAT-OBD2-0.2.1-live-arm64-debug.apk
adb shell am start -W -n org.matdiagnostic.matobd2/org.kivy.android.PythonActivity
sleep 7
adb shell pidof org.matdiagnostic.matobd2
adb shell dumpsys package org.matdiagnostic.matobd2 | grep 'versionName=0.2.1'
