import sys
import unittest
import subprocess
from datetime import datetime
from tempfile import TemporaryDirectory
from pathlib import Path

from workbench.apk_analysis import (
    discover_aapt2,
    extract_resource_name,
    parse_badging_info,
    parse_string_resources,
    parse_string_resource,
)
from workbench.commands import ToolCommandBuilder
from workbench.constants import (
    APP_PACKAGE,
    APP_SERVICE,
    SYSTEM_APK_DIR,
    SYSTEM_APK_NAME,
)
from workbench.config import WorkbenchConfig
from workbench.device_control import AdbDeviceController, parse_package_apk_path
from workbench.diagnostics import (
    summarize_top_activities,
    system_apk_adb_commands,
)
from workbench.log_capture import LogCaptureSession, default_log_filename


class TopActivitySummaryTest(unittest.TestCase):
    def test_summarizes_top_activity_per_display(self) -> None:
        output = """
Display #0 (activities from top to bottom):
  mResumedActivity: ActivityRecord{123 u10 com.arcvideo.car.iqy.video/.PlayerActivity t100}
Display #4 (activities from top to bottom):
  topResumedActivity=ActivityRecord{456 u10 cn.cmvideo.car.play/.MultiPlayerActivity t200}
"""

        summary = summarize_top_activities(output)

        self.assertIn(
            "0 | mResumedActivity     | "
            "com.arcvideo.car.iqy.video/.PlayerActivity",
            summary,
        )
        self.assertIn(
            "4 | topResumedActivity   | "
            "cn.cmvideo.car.play/.MultiPlayerActivity",
            summary,
        )

    def test_returns_guidance_when_no_activity_matches(self) -> None:
        summary = summarize_top_activities("Display #0\n  no resumed activity")

        self.assertIn("未从 dumpsys activity activities 中识别到", summary)

    def test_prefers_resumed_activity_over_task_top_activity(self) -> None:
        output = """
Display #0 (activities from top to bottom):
  topActivity=com.example/.BackgroundActivity displayId=0
  mResumedActivity: ActivityRecord{123 u10 com.example/.ForegroundActivity t100}
"""

        summary = summarize_top_activities(output)

        self.assertIn("com.example/.ForegroundActivity", summary)
        self.assertNotIn("com.example/.BackgroundActivity", summary)

    def test_resolves_activity_alias_to_implementation_activity(self) -> None:
        output = """
Display #0 (activities from top to bottom):
  topResumedActivity=ActivityRecord{312161d u10 com.patac.hmi.media/.AliasNameQQ t1000044}
  * Hist  #0: ActivityRecord{312161d u10 com.patac.hmi.media/.AliasNameQQ t1000044}
    packageName=com.patac.hmi.media processName=com.patac.hmi.media
    mActivityComponent=com.patac.hmi.media/.presentation.basic.home.ui.AudioBasicActivity
"""

        summary = summarize_top_activities(output)

        self.assertIn("com.patac.hmi.media/.AliasNameQQ", summary)
        self.assertIn(
            "com.patac.hmi.media/.presentation.basic.home.ui.AudioBasicActivity",
            summary,
        )
        self.assertIn("activity-alias", summary)

    def test_ignores_global_focused_app_without_reliable_display_id(self) -> None:
        output = """
Display #5 (activities from top to bottom):
  topResumedActivity=ActivityRecord{a4c8add u10 com.patac.launcher/.Display5Activity t1000047}
Display #11 (activities from top to bottom):
  mFocusedApp=ActivityRecord{ccb302b u10 com.example/.PassengerActivity t1000052}
"""

        summary = summarize_top_activities(output)

        self.assertIn("com.patac.launcher/.Display5Activity", summary)
        self.assertNotIn("com.example/.PassengerActivity", summary)
        self.assertNotIn("       11 |", summary)


class ApkResourceAnalysisTest(unittest.TestCase):
    def test_parses_default_and_zh_cn_string_values(self) -> None:
        output = """
      resource 0x7f0f0081 string/three_fingers_drag
        () "Drag wth three fingers to share the screen"
        (zh-rCN) "可以三指拖动页面进行投屏2222"
      resource 0x7f0f0082 string/another_string
        () "another value"
"""

        resource = parse_string_resource(output, "three_fingers_drag")

        self.assertIsNotNone(resource)
        assert resource is not None
        self.assertEqual("0x7f0f0081", resource.resource_id)
        self.assertEqual(
            "Drag wth three fingers to share the screen",
            resource.value_for("default"),
        )
        self.assertEqual(
            "可以三指拖动页面进行投屏2222",
            resource.value_for("zh-rCN"),
        )

    def test_returns_none_when_resource_is_missing(self) -> None:
        self.assertIsNone(parse_string_resource("resource 0x1 string/other", "target"))

    def test_parses_multiple_string_resources(self) -> None:
        output = """
      resource 0x7f0f0081 string/three_fingers_drag
        () "Drag with three fingers to share the screen"
        (zh-rCN) "可以三指拖动页面进行投屏"
      resource 0x7f0f007e string/share_play_title
        () "Share Play"
        (zh-rCN) "一起看"
"""

        resources = parse_string_resources(output)

        self.assertEqual(2, len(resources))
        self.assertEqual("three_fingers_drag", resources[0].name)
        self.assertEqual("share_play_title", resources[1].name)
        self.assertEqual("一起看", resources[1].value_for("zh-rCN"))

    def test_uses_configured_aapt2_path(self) -> None:
        with TemporaryDirectory() as directory:
            executable = Path(directory) / "aapt2.exe"
            executable.touch()

            discovered = discover_aapt2(str(executable))

        self.assertEqual(executable.resolve(), discovered)

    def test_parses_badging_info(self) -> None:
        output = """
package: name='com.patac.hmi.display.mirror' versionCode='1' versionName='1.0_202607061312'
minSdkVersion:'32'
targetSdkVersion:'34'
application-label:'SGMDisplayMirror'
"""

        info = parse_badging_info(output)

        self.assertEqual("com.patac.hmi.display.mirror", info.package_name)
        self.assertEqual("1", info.version_code)
        self.assertEqual("1.0_202607061312", info.version_name)
        self.assertEqual("32", info.min_sdk_version)
        self.assertEqual("34", info.target_sdk_version)
        self.assertEqual("SGMDisplayMirror", info.application_label)

    def test_extracts_resource_name_from_user_query(self) -> None:
        self.assertEqual(
            "three_fingers_drag",
            extract_resource_name('apk字符串id <string name = "three_fingers_drag">'),
        )
        self.assertEqual(
            "three_fingers_drag",
            extract_resource_name("string/three_fingers_drag"),
        )
        self.assertEqual(
            "three_fingers_drag",
            extract_resource_name("three_fingers_drag"),
        )
        self.assertEqual("", extract_resource_name("versionName"))


class AdbCommandTemplateTest(unittest.TestCase):
    def test_contains_manual_system_apk_replacement_commands(self) -> None:
        commands = system_apk_adb_commands()

        self.assertIn("adb root", commands)
        self.assertIn("adb remount", commands)
        self.assertIn("SGMDisplayMirror.apk.bak", commands)
        self.assertIn(
            'adb shell "chmod 0644 /system/app/SGMDisplayMirror/SGMDisplayMirror.apk"',
            commands,
        )
        self.assertIn(
            r'adb push "E:\SGMDisplayMirror\presentation\build\outputs\apk\buick\debug\SGMDisplayMirror-buick.apk" '
            r"/system/app/SGMDisplayMirror/SGMDisplayMirror.apk",
            commands,
        )
        self.assertIn("findstr /I", commands)
        self.assertIn(
            'adb shell "ls -l /system/app/SGMDisplayMirror/"',
            commands,
        )
        self.assertIn("不会自动执行任何命令", commands)

    def test_reads_external_template_each_time(self) -> None:
        with TemporaryDirectory() as directory:
            template = Path(directory) / "adb_commands.txt"
            template.write_text("first {LOCAL_APK}", encoding="utf-8")
            first = system_apk_adb_commands(template, r"E:\first.apk")
            template.write_text("second {SYSTEM_APK_PATH}", encoding="utf-8")
            second = system_apk_adb_commands(template, r"E:\second.apk")

        self.assertIn(r"first E:\first.apk", first)
        self.assertNotIn("first", second)
        self.assertIn(
            "second /system/app/SGMDisplayMirror/SGMDisplayMirror.apk",
            second,
        )

    def test_frozen_dist_prefers_repo_level_template(self) -> None:
        frozen_before = getattr(sys, "frozen", None)
        with TemporaryDirectory() as directory:
            root = Path(directory)
            dist = root / "dist"
            dist.mkdir()
            (root / "adb_commands.txt").write_text("repo template", encoding="utf-8")
            (dist / "adb_commands.txt").write_text("dist template", encoding="utf-8")
            sys.frozen = True
            rendered = system_apk_adb_commands(dist / "adb_commands.txt")

        if frozen_before is None:
            delattr(sys, "frozen")
        else:
            sys.frozen = frozen_before

        self.assertIn("repo template", rendered)
        self.assertNotIn("dist template", rendered)


class ToolCommandBuilderTest(unittest.TestCase):
    def test_top_activity_command_selects_serial(self) -> None:
        request = ToolCommandBuilder("adb.exe", "scrcpy.exe", "serial-1").dump_top_activity()

        self.assertEqual(
            [
                "adb.exe",
                "-s",
                "serial-1",
                "shell",
                "dumpsys",
                "activity",
                "activities",
            ],
            request.argv,
        )
        self.assertIsNotNone(request.output_transform)

    def test_logcat_command_selects_serial(self) -> None:
        command = ToolCommandBuilder("adb.exe", "scrcpy.exe", "serial-1").logcat()

        self.assertEqual(["adb.exe", "-s", "serial-1", "logcat"], command)

    def test_device_control_commands_select_serial_and_user(self) -> None:
        builder = ToolCommandBuilder("adb.exe", "scrcpy.exe", "serial-1")

        self.assertEqual(["adb.exe", "-s", "serial-1", "reboot"], builder.reboot_device())
        self.assertEqual(
            ["adb.exe", "-s", "serial-1", "shell", "pidof", APP_PACKAGE],
            builder.app_pid(),
        )
        self.assertEqual(
            [
                "adb.exe", "-s", "serial-1", "shell", "am", "force-stop",
                "--user", "10", APP_PACKAGE,
            ],
            builder.force_stop_app("10"),
        )
        self.assertEqual(
            [
                "adb.exe", "-s", "serial-1", "shell", "am", "startservice",
                "--user", "10", "-n", APP_SERVICE,
            ],
            builder.start_app_service("10"),
        )
        self.assertEqual(
            ["adb.exe", "-s", "serial-1", "shell", "pm", "path", APP_PACKAGE],
            builder.package_path(),
        )
        self.assertEqual(
            [
                "adb.exe", "-s", "serial-1", "shell", "dumpsys", "package",
                APP_PACKAGE,
            ],
            builder.inspect_debug_receiver().argv,
        )
        self.assertEqual(
            ["adb.exe", "-s", "serial-1", "pull", "/system/app/a.apk", "a.apk"],
            builder.pull("/system/app/a.apk", "a.apk"),
        )
        self.assertEqual(
            [
                "adb.exe", "-s", "serial-1", "push", "SGMDisplayMirror.apk",
                "/system/app/SGMDisplayMirror",
            ],
            builder.push("SGMDisplayMirror.apk", "/system/app/SGMDisplayMirror"),
        )
        self.assertEqual(
            [
                "adb.exe", "-s", "serial-1", "shell", "ls", "-l",
                "/system/app/SGMDisplayMirror/",
            ],
            builder.list_remote_directory("/system/app/SGMDisplayMirror/"),
        )


class ApkDeploymentTest(unittest.TestCase):
    def test_parses_system_app_package_path(self) -> None:
        output = "package:/system/app/SGMDisplayMirror/SGMDisplayMirror.apk\n"

        self.assertEqual(
            "/system/app/SGMDisplayMirror/SGMDisplayMirror.apk",
            parse_package_apk_path(output),
        )

    def test_rejects_data_app_update_path(self) -> None:
        output = "package:/data/app/~~token/com.patac.hmi.display.mirror/base.apk\n"

        self.assertEqual("", parse_package_apk_path(output))

    def test_push_stages_buick_apk_with_system_filename(self) -> None:
        builder = ToolCommandBuilder("adb.exe", "scrcpy.exe", "serial-1")
        progress_messages: list[str] = []
        controller = AdbDeviceController(builder, progress_messages.append, 0)
        commands: list[list[str]] = []

        def run_logged_command(index, total, title, command, timeout, markers):
            commands.append(command)
            stdout = SYSTEM_APK_NAME if title.startswith("ls -l") else ""
            return subprocess.CompletedProcess(command, 0, stdout, ""), True

        controller._run_logged_command = run_logged_command
        controller._device_state = lambda: "device"

        with TemporaryDirectory() as directory:
            source_apk = Path(directory) / "SGMDisplayMirror-buick.apk"
            source_apk.write_bytes(b"test-apk")

            result = controller.push_system_apk(source_apk, 180)

        push_command = next(command for command in commands if "push" in command)
        staged_path = Path(push_command[-2])
        self.assertTrue(result.success, result.message)
        self.assertEqual(SYSTEM_APK_NAME, staged_path.name)
        self.assertEqual(SYSTEM_APK_DIR, push_command[-1])
        self.assertNotEqual(source_apk, staged_path)
        self.assertFalse(staged_path.exists())
        self.assertIn("SGMDisplayMirror-buick.apk", result.message)
        self.assertTrue(any("staged=SGMDisplayMirror.apk" in item for item in progress_messages))


class LogCaptureSessionTest(unittest.TestCase):
    def test_exports_filtered_log_session_as_utf8(self) -> None:
        session = LogCaptureSession()
        with TemporaryDirectory() as directory:
            destination = Path(directory) / "导出日志.log"
            session.start(["adb", "logcat"], "serial-1", ["TaskUtils"])
            session.append("测试日志 TaskUtils")

            size = session.export_to(destination)
            text = destination.read_text(encoding="utf-8")

            self.assertGreater(size, 0)
            self.assertIn("serial: serial-1", text)
            self.assertIn("测试日志 TaskUtils", text)
        session.close(delete=True)

    def test_default_log_filename_is_windows_safe(self) -> None:
        filename = default_log_filename(
            "device:123",
            datetime(2026, 6, 10, 14, 30, 5),
        )

        self.assertEqual(
            "SGMDisplayMirror_logcat_device_123_20260610_143005.log",
            filename,
        )


class WorkbenchConfigTest(unittest.TestCase):
    def test_uses_builtin_defaults_without_external_config(self) -> None:
        with TemporaryDirectory() as directory:
            config = WorkbenchConfig(Path(directory))

        self.assertEqual("adb", config.data["adb_path"])
        self.assertEqual(0, config.data["display_presets"][0]["display_id"])
        apk_path = Path(config.data["apk_path"])
        self.assertEqual(".apk", apk_path.suffix.lower())
        self.assertTrue(str(apk_path).startswith("E:\\SGMDisplayMirror\\"))


if __name__ == "__main__":
    unittest.main()
