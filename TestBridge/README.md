# CanTestRunner TestBridge

Minimal Android bridge app scaffold for `CanTestRunner` YAML scenarios.

Current scope:

- Receive `adb shell am broadcast -a com.patac.testbridge.ACTION --es payload <json>`.
- Parse the `payload` JSON extra.
- Route `domain=fsa` commands.
- Emit stable `TestBridge` and `FsaArbiter` logcat lines for scenario assertions.
- Keep the real FSA/vendor integration behind `FsaBridge`, so the broadcast protocol stays stable.

The default router now uses `RealFsaBridge`. Both `set_screen_off` and `set_rest_mode` call the vehicle FSA screen-off API `setSetScreenOffState(value, 101)`, while TestBridge keeps the RestMode priority guard before allowing a later Mirror `value=false` request.

Build:

```powershell
.\gradlew.bat :app:assembleDebug --no-daemon --no-build-cache --stacktrace --console=plain -g .\.gradle-user-home
```

APK output:

```text
app/build/outputs/apk/debug/app-debug.apk
```

Example:

```powershell
adb shell am broadcast -a com.patac.testbridge.ACTION --es payload "{\"domain\":\"fsa\",\"action\":\"set_rest_mode\",\"owner\":\"RestMode\",\"displayId\":0,\"value\":true}"
```
