APP_PACKAGE = "com.patac.hmi.display.mirror"
APK_TEMP_PATH = "/data/local/tmp/SGMDisplayMirror.apk"
SYSTEM_APK_DIR = "/system/app/SGMDisplayMirror"
SYSTEM_APK_NAME = "SGMDisplayMirror.apk"
SYSTEM_APK_PATH = f"{SYSTEM_APK_DIR}/{SYSTEM_APK_NAME}"
VERSION_MARKER_RESOURCE = "three_fingers_drag"
APP_SERVICE = (
    "com.patac.hmi.display.mirror/"
    ".presentation.service.PatacDisplayMirrorService"
)
DEBUG_RECEIVER = "com.patac.hmi.display.mirror.debugprovider.DebugMirrorCommandReceiver"
DEBUG_ACTION = "com.patac.hmi.display.mirror.DEBUG_COMMAND"
