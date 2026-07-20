from __future__ import annotations

import unittest
from collections.abc import Sequence

from scenario_runner.models import CommandResult
from scenario_runner.test_bridge import run_test_bridge_check


class TestBridgeCheckTest(unittest.TestCase):
    def test_check_passes_when_package_receiver_and_logs_are_present(self) -> None:
        report = run_test_bridge_check(runner=_fake_success_runner)

        self.assertTrue(report.passed)
        text = "\n".join(report.lines)
        self.assertIn("[PASS] App 已安装", text)
        self.assertIn("[PASS] Receiver 已声明", text)
        self.assertIn("[PASS] 广播接收有效", text)
        self.assertIn("检测结论：PASS", text)

    def test_check_fails_when_package_is_missing(self) -> None:
        report = run_test_bridge_check(runner=_fake_missing_package_runner)

        self.assertFalse(report.passed)
        text = "\n".join(report.lines)
        self.assertIn("[FAIL] App 未安装或包名不匹配", text)
        self.assertIn("检测结论：FAIL", text)


def _fake_success_runner(command: Sequence[str], timeout_seconds: float) -> CommandResult:
    del timeout_seconds
    args = list(command)
    if args[-1] == "version":
        return _result(args, stdout="Android Debug Bridge version 1.0.41\n")
    if args[-1] == "devices":
        return _result(args, stdout="List of devices attached\nABC123\tdevice\n")
    if args[-3:] == ["pm", "path", "com.patac.testbridge"]:
        return _result(args, stdout="package:/data/app/com.patac.testbridge/base.apk\n")
    if args[-3:] == ["dumpsys", "package", "com.patac.testbridge"]:
        return _result(
            args,
            stdout=(
                "Package [com.patac.testbridge]\n"
                "  versionCode=1 minSdk=32 targetSdk=34\n"
                "  versionName=0.1.0\n"
                "  com.patac.testbridge.receiver.TestBridgeReceiver\n"
            ),
        )
    if args[-1] == "-c":
        return _result(args)
    if "broadcast" in args:
        return _result(args, stdout="Broadcast completed: result=0\n")
    if "logcat" in args and "-d" in args:
        return _result(
            args,
            stdout=(
                "TestBridge: request domain=fsa action=health_check owner=CanTestRunner displayId=0 value=false\n"
                "FsaArbiter: decision owner=CanTestRunner result=IGNORED value=false reason=unsupported_fsa_action_health_check\n"
                "TestBridge: response domain=fsa action=health_check owner=CanTestRunner result=IGNORED\n"
            ),
        )
    return _result(args)


def _fake_missing_package_runner(command: Sequence[str], timeout_seconds: float) -> CommandResult:
    result = _fake_success_runner(command, timeout_seconds)
    args = list(command)
    if args[-3:] == ["pm", "path", "com.patac.testbridge"]:
        return _result(args, return_code=1, stderr="package not found\n")
    return result


def _result(
    command: Sequence[str],
    *,
    return_code: int = 0,
    stdout: str = "",
    stderr: str = "",
) -> CommandResult:
    return CommandResult(
        command=list(command),
        return_code=return_code,
        stdout=stdout,
        stderr=stderr,
        duration_ms=1,
    )


if __name__ == "__main__":
    unittest.main()
