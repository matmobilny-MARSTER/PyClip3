"""Restrict generated SDL/p4a Android code to the runtime used by MAT OBD2."""
from pathlib import Path
import re


def omit(source, start, end):
    """Remove a pinned upstream block bounded by declarations."""
    if start not in source:
        return source
    before, remainder = source.split(start, 1)
    return before + end + remainder.split(end, 1)[1]


def patch_generated_runtime(dist):
    root = Path(dist) / "src/main"
    manifest = root / "AndroidManifest.xml"
    java = root / "java"
    text = manifest.read_text(encoding="utf-8")
    text, count = re.subn(r'\bandroid:debuggable="(?:true|false)"', "", text)
    if count > 1:
        raise ValueError("Unexpected manifest: multiple debug attributes")
    if "<service " in text or 'android.permission.WAKE_LOCK' in text:
        raise ValueError("Review runtime patch before enabling services or wakelocks")
    if 'android:enableOnBackInvokedCallback=' not in text:
        text = text.replace("<application ", '<application android:enableOnBackInvokedCallback="true" ', 1)
    if "android.hardware.bluetooth" not in text and "<uses-permission" in text:
        devices = ('<uses-feature android:name="android.hardware.bluetooth" android:required="false" />\n'
                   '    <uses-feature android:name="android.hardware.usb.host" android:required="false" />\n    ')
        text = text.replace("<uses-permission", devices + "<uses-permission", 1)
    text = re.sub(r'(android:name="android.permission.BLUETOOTH")\s*/>', r'\1 android:maxSdkVersion="30" />', text)
    text = re.sub(r'\s*<meta-data android:name="wakelock" android:value="0"\s*/>', "", text)
    manifest.write_text(text, encoding="utf-8")

    activity = java / "org/kivy/android/PythonActivity.java"
    text = activity.read_text(encoding="utf-8")
    text = text.replace("import android.os.PowerManager;\n", "")
    text = text.replace("    private PowerManager.WakeLock mWakeLock = null;\n", "")
    text = omit(text, "                PowerManager pm =", '                if (mActivity.mMetaData.getInt("surface.transparent")')
    text = re.sub(r'^        if \((?:this\.)?mWakeLock[^\n]*\n[^}]+}\n', "", text, flags=re.MULTILINE)
    text = omit(text, "    public static void start_service(", "    /** Loading screen view")
    # Use SDL's keyboard event path for Android 13+ back gestures.
    registration = "        this.mActivity = this;"
    if "getOnBackInvokedDispatcher()" not in text:
        text = text.replace(registration, registration + '''
        if (android.os.Build.VERSION.SDK_INT >= 33) {
            getOnBackInvokedDispatcher().registerOnBackInvokedCallback(
                    android.window.OnBackInvokedDispatcher.PRIORITY_DEFAULT, () -> {
                        if (SDLActivity.mBrokenLibraries || !mAppConfirmedActive) {
                            finishAfterTransition();
                            return;
                        }
                        SDLActivity.onNativeKeyDown(KeyEvent.KEYCODE_BACK);
                        SDLActivity.onNativeKeyUp(KeyEvent.KEYCODE_BACK);
                    });
        }''', 1)
    if "KeyEvent.KEYCODE_BACK" in text and "import android.view.KeyEvent;" not in text:
        text = text.replace("import android.view.View;", "import android.view.KeyEvent;\nimport android.view.View;")
    activity.write_text(text, encoding="utf-8")

    service = java / "org/kivy/android/PythonService.java"
    if service.exists():
        text = service.read_text(encoding="utf-8")
        text = omit(text, "        boolean serviceStartAsForeground =", "        pythonServiceArgument =")
        text = omit(text, "        if (serviceStartAsForeground)", "        return startType();")
        text = omit(text, "    protected void doStartForeground(", "    @Override\n    public void onDestroy()")
        text = re.sub(r"^import android\.(?:app\.(?:Notification\w*|PendingIntent)|graphics\.Color|os\.Build);\n",
                      "", text, flags=re.MULTILINE)
        service.write_text(text, encoding="utf-8")

    sdl = java / "org/libsdl/app"
    hid = sdl / "HIDDeviceManager.java"
    if hid.exists():
        text = hid.read_text(encoding="utf-8")
        # Strip unused Steam Controller BLE, retaining the native HID API and USB HID.
        text = omit(text, "    private final BroadcastReceiver mBluetoothBroadcast", "    private HIDDeviceManager(")
        text = omit(text, "    private void initializeBluetooth()", "    private void close()")
        text = re.sub(r"^.*(?:android\.bluetooth\.|mBluetooth\w*|mLastBluetoothDevices|mIsChromebook|"
                      r"mHandler;|android\.os\.(?:Handler|Looper);|content\.pm\.PackageManager;).*\n",
                      "", text, flags=re.MULTILINE)
        text = text.replace("        shutdownBluetooth();\n", "")
        text = text.replace("        if (bluetooth) {\n            initializeBluetooth();\n        }\n", "")
        text = text.replace("        mContext.registerReceiver(mUsbBroadcast, filter);", """        if (Build.VERSION.SDK_INT >= 33) {
            mContext.registerReceiver(mUsbBroadcast, filter, Context.RECEIVER_NOT_EXPORTED);
        } else {
            mContext.registerReceiver(mUsbBroadcast, filter);
        }""") if "Context.RECEIVER_NOT_EXPORTED" not in text else text
        hid.write_text(text, encoding="utf-8")
        (sdl / "HIDDeviceBLESteamController.java").unlink(missing_ok=True)

    sdl_activity = sdl / "SDLActivity.java"
    if sdl_activity.exists():
        text = sdl_activity.read_text(encoding="utf-8")
        text = omit(text, "    @Override\n    public void onBackPressed()", "    // Called by JNI from SDL.\n    public static void manualBackButton()")
        text = text.replace("        super.onBackPressed();", "        finishAfterTransition();")
        sdl_activity.write_text(text, encoding="utf-8")

    hardware = java / "org/renpy/android/Hardware.java"
    if hardware.exists():
        text = hardware.read_text(encoding="utf-8")
        if "android.permission.ACCESS_WIFI_STATE" not in text:
            text = text.replace("                        latestResult = w.getScanResults(); // Returns a <list> of scanResults",
                                '''                        if (c.checkSelfPermission("android.permission.ACCESS_WIFI_STATE")
                                == android.content.pm.PackageManager.PERMISSION_GRANTED) {
                            latestResult = w.getScanResults();
                        }''')
            text = text.replace("        final NetworkInfo activeNetwork =", '''        if (context.checkSelfPermission("android.permission.ACCESS_NETWORK_STATE")
                != android.content.pm.PackageManager.PERMISSION_GRANTED) return false;
        final NetworkInfo activeNetwork =''')
        hardware.write_text(text, encoding="utf-8")


def after_apk_build(toolchain):
    patch_generated_runtime(toolchain._dist.dist_dir)
