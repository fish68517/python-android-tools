from __future__ import annotations

import json
import subprocess
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from scenario_runner.models import CommandResult
from scenario_runner.process import run_process


DEFAULT_PACKAGE = "com.patac.testbridge"
DEFAULT_COMPONENT = "com.patac.testbridge/.receiver.TestBridgeReceiver"
DEFAULT_ACTION = "com.patac.testbridge.ACTION"
DEFAULT_PAYLOAD = {
    "domain": "fsa",
    "action": "health_check",
    "owner": "CanTestRunner",
    "displayId": 0,
    "value": False,
}

Runner = Callable[[Sequence[str], float], CommandResult]


@dataclass(frozen=True)
class TestBridgeCheckReport:
    passed: bool
    lines: list[str]


def run_test_bridge_check(
    *,
    adb_path: str = "adb",
    serial: str | None = None,
    package: str = DEFAULT_PACKAGE,
    component: str = DEFAULT_COMPONENT,
    action: str = DEFAULT_ACTION,
    timeout_seconds: float = 10,
    runner: Runner | None = None,
) -> TestBridgeCheckReport:
    actual_runner = runner or _run_command
    adb_prefix = [adb_path]
    if serial:
        adb_prefix.extend(["-s", serial])

    lines = [
        "[TestBridge] 开始检测设备端 TestBridge",
        f"[TestBridge] package={package}",
        f"[TestBridge] component={component}",
        f"[TestBridge] action={action}",
    ]
    failed = False

    version = _run_step(lines, actual_runner, adb_prefix + ["version"], timeout_seconds)
    if version.succeeded:
        first_line = _first_non_empty_line(version.stdout)
        lines.append(f"[PASS] ADB 可执行：{first_line or 'adb version 正常返回'}")
    else:
        lines.append(f"[FAIL] ADB 可执行：{_command_error(version)}")
        return TestBridgeCheckReport(False, lines)

    devices = _run_step(lines, actual_runner, adb_prefix + ["devices"], timeout_seconds)
    connected, detail = _device_status(devices.stdout, serial)
    if devices.succeeded and connected:
        lines.append(f"[PASS] 目标设备：{detail}")
    else:
        lines.append(f"[FAIL] 目标设备：{detail}")
        return TestBridgeCheckReport(False, lines)

    pm_path = _run_step(
        lines,
        actual_runner,
        adb_prefix + ["shell", "pm", "path", package],
        timeout_seconds,
    )
    if pm_path.succeeded and "package:" in pm_path.stdout:
        lines.append(f"[PASS] App 已安装：{_first_non_empty_line(pm_path.stdout)}")
    else:
        lines.append(f"[FAIL] App 未安装或包名不匹配：{_command_error(pm_path)}")
        failed = True

    dumpsys = _run_step(
        lines,
        actual_runner,
        adb_prefix + ["shell", "dumpsys", "package", package],
        timeout_seconds,
    )
    receiver_name = _receiver_class_name(component)
    if dumpsys.succeeded and receiver_name in dumpsys.stdout:
        lines.append(f"[PASS] Receiver 已声明：{receiver_name}")
        for info_line in _package_info_lines(dumpsys.stdout):
            lines.append(f"[INFO] {info_line}")
    else:
        lines.append(f"[FAIL] Receiver 未在 dumpsys package 中找到：{receiver_name}")
        failed = True

    _run_step(lines, actual_runner, adb_prefix + ["logcat", "-c"], timeout_seconds)
    payload = json.dumps(DEFAULT_PAYLOAD, ensure_ascii=False, separators=(",", ":"))
    broadcast = _run_step(
        lines,
        actual_runner,
        adb_prefix
        + [
            "shell",
            "am",
            "broadcast",
            "-a",
            action,
            "-n",
            component,
            "--es",
            "payload",
            payload,
        ],
        timeout_seconds,
    )
    broadcast_text = f"{broadcast.stdout}\n{broadcast.stderr}"
    if broadcast.succeeded and (
        "Broadcast completed" in broadcast_text or "result=" in broadcast_text
    ):
        lines.append(f"[PASS] 广播命令已发送：{_compact_output(broadcast_text)}")
    else:
        lines.append(f"[FAIL] 广播命令发送失败：{_command_error(broadcast)}")
        failed = True

    if runner is None:
        time.sleep(1.0)
    logcat = _run_step(
        lines,
        actual_runner,
        adb_prefix + ["logcat", "-d", "-v", "time", "-s", "TestBridge:I", "FsaArbiter:I", "*:S"],
        timeout_seconds,
    )
    log_text = logcat.stdout
    request_seen = "request domain=fsa action=health_check owner=CanTestRunner" in log_text
    response_seen = "response domain=fsa action=health_check owner=CanTestRunner" in log_text
    fsa_seen = "unsupported_fsa_action_health_check" in log_text
    if logcat.succeeded and request_seen and response_seen and fsa_seen:
        lines.append("[PASS] 广播接收有效：logcat 已看到 TestBridge request/response 和 FsaArbiter 路由日志")
    else:
        lines.append("[FAIL] 广播接收无效：未在 logcat 中同时看到 request、response、FsaArbiter 三类健康检查日志")
        lines.append("[INFO] 期望日志片段：")
        lines.append("[INFO]   TestBridge: request domain=fsa action=health_check owner=CanTestRunner")
        lines.append("[INFO]   FsaArbiter: decision owner=CanTestRunner result=IGNORED ... unsupported_fsa_action_health_check")
        lines.append("[INFO]   TestBridge: response domain=fsa action=health_check owner=CanTestRunner result=IGNORED")
        if log_text.strip():
            lines.append("[INFO] 当前抓到的相关日志：")
            lines.extend(f"[INFO]   {line}" for line in log_text.splitlines()[-20:])
        else:
            lines.append("[INFO] 当前没有抓到 TestBridge/FsaArbiter 相关日志")
        failed = True

    if failed:
        lines.append("[TestBridge] 检测结论：FAIL，请优先检查包名、Receiver、安装用户、签名权限和 logcat 输出。")
    else:
        lines.append("[TestBridge] 检测结论：PASS，设备端 TestBridge 已安装，并且可以收到 CanTestRunner 广播。")
    return TestBridgeCheckReport(not failed, lines)


def _run_command(command: Sequence[str], timeout_seconds: float) -> CommandResult:
    return run_process(command, timeout_seconds=timeout_seconds)


def _run_step(
    lines: list[str],
    runner: Runner,
    command: Sequence[str],
    timeout_seconds: float,
) -> CommandResult:
    lines.append(f"[CMD] {subprocess.list2cmdline([str(part) for part in command])}")
    return runner(command, timeout_seconds)


def _device_status(output: str, serial: str | None) -> tuple[bool, str]:
    rows = [
        line.split()
        for line in output.splitlines()[1:]
        if line.strip() and not line.lower().startswith("list of devices")
    ]
    devices = [(parts[0], parts[1]) for parts in rows if len(parts) >= 2]
    ready = [(device_serial, state) for device_serial, state in devices if state == "device"]
    if serial:
        matched = [state for device_serial, state in devices if device_serial == serial]
        if matched and matched[0] == "device":
            return True, f"serial={serial}; state=device"
        if matched:
            return False, f"serial={serial}; state={matched[0]}"
        return False, f"serial={serial}; 未在 adb devices 中找到"
    if len(ready) == 1:
        return True, f"serial={ready[0][0]}; state=device"
    if not ready:
        return False, "没有处于 device 状态的设备；如果显示 unauthorized，请在设备上确认 USB 调试授权"
    return False, f"发现 {len(ready)} 台 device 状态设备；请在命令行使用 --serial 指定目标设备"


def _receiver_class_name(component: str) -> str:
    package, class_name = component.split("/", 1)
    if class_name.startswith("."):
        return package + class_name
    return class_name


def _package_info_lines(output: str) -> list[str]:
    result: list[str] = []
    for line in output.splitlines():
        stripped = line.strip()
        if stripped.startswith(("versionCode=", "versionName=", "firstInstallTime=", "lastUpdateTime=")):
            result.append(stripped)
        if len(result) >= 4:
            break
    return result


def _first_non_empty_line(output: str) -> str:
    return next((line.strip() for line in output.splitlines() if line.strip()), "")


def _command_error(result: CommandResult) -> str:
    text = _compact_output(f"{result.stdout}\n{result.stderr}")
    return text or f"return_code={result.return_code}"


def _compact_output(output: str, *, limit: int = 240) -> str:
    text = " ".join(line.strip() for line in output.splitlines() if line.strip())
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."
