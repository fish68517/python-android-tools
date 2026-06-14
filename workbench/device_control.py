from __future__ import annotations

import subprocess
import threading
import time
import hashlib
import shutil
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import re
from typing import Callable

from .commands import ToolCommandBuilder
from .apk_analysis import parse_string_resource
from .constants import (
    APK_TEMP_PATH,
    APP_PACKAGE,
    SYSTEM_APK_DIR,
    SYSTEM_APK_NAME,
    SYSTEM_APK_PATH,
    VERSION_MARKER_RESOURCE,
)
from .workers import creation_flags


ProgressCallback = Callable[[str], None]


@dataclass(frozen=True)
class ProcessCheckResult:
    running: bool
    pid: str = ""


@dataclass(frozen=True)
class WorkflowResult:
    success: bool
    message: str


def parse_package_apk_path(output: str) -> str:
    paths = [
        line.removeprefix("package:").strip()
        for line in output.splitlines()
        if line.strip().startswith("package:")
    ]
    system_paths = [
        path
        for path in paths
        if path.startswith(("/system/app/", "/system/priv-app/"))
        and path.endswith(".apk")
    ]
    if not system_paths:
        return ""
    for path in system_paths:
        if path.endswith("/SGMDisplayMirror.apk"):
            return path
    for path in system_paths:
        if path.endswith("/base.apk"):
            return path
    return system_paths[0]


class AdbDeviceController:
    def __init__(
        self,
        builder: ToolCommandBuilder,
        progress: ProgressCallback,
        poll_interval: float = 2.0,
        aapt2_path: Path | None = None,
    ):
        self.builder = builder
        self.progress = progress
        self.poll_interval = max(poll_interval, 0.1)
        self.aapt2_path = aapt2_path
        self._cancelled = threading.Event()

    def cancel(self) -> None:
        self._cancelled.set()

    def reboot_and_verify(
        self,
        timeout_seconds: float,
    ) -> WorkflowResult:
        deadline = time.monotonic() + timeout_seconds
        self.progress("发送 adb reboot，等待设备进入离线状态")
        reboot = self._run(self.builder.reboot_device(), timeout=15)
        if reboot.returncode != 0:
            return WorkflowResult(False, self._command_error("adb reboot 失败", reboot))

        if not self._wait_for_device_offline(deadline):
            return WorkflowResult(False, "未检测到设备离线，无法确认车机已执行重启")

        self.progress("已检测到设备离线，等待 ADB 重新上线")
        if not self._wait_until(
            deadline,
            lambda: self._device_state() == "device",
        ):
            return WorkflowResult(False, "等待 ADB 设备重新上线超时")

        self.progress("ADB 已重新上线，等待 Android 启动完成")
        if not self._wait_until(
            deadline,
            lambda: self._read(self.builder.boot_completed()) == "1",
        ):
            return WorkflowResult(False, "等待 sys.boot_completed=1 超时")

        self.progress(f"系统启动完成，检测 {APP_PACKAGE} 进程")
        process = self._wait_for_process(deadline, running=True)
        if not process.running:
            return WorkflowResult(
                False,
                f"车机已启动，但超时未检测到 {APP_PACKAGE} 进程",
            )
        return WorkflowResult(True, f"程序启动成功，PID={process.pid}")

    def force_restart_app(
        self,
        timeout_seconds: float,
    ) -> WorkflowResult:
        user_id = self._read(self.builder.current_user())
        if not user_id.isdigit():
            return WorkflowResult(False, f"无法获取当前 Android userId：{user_id or '<empty>'}")

        before = self.check_process()
        before_pid = before.pid or "<not-running>"
        self.progress(
            f"当前 userId={user_id}，旧进程 PID={before_pid}，执行 force-stop"
        )
        stopped = self._run(self.builder.force_stop_app(user_id), timeout=15)
        if stopped.returncode != 0:
            return WorkflowResult(False, self._command_error("force-stop 失败", stopped))

        stop_deadline = time.monotonic() + min(timeout_seconds, 15)
        if not self._wait_for_process(stop_deadline, running=False).running:
            self.progress("旧进程已退出，显式启动 PatacDisplayMirrorService")
        else:
            return WorkflowResult(False, f"旧进程未退出，PID={before_pid}")

        started = self._run(self.builder.start_app_service(user_id), timeout=20)
        start_output = f"{started.stdout}\n{started.stderr}".lower()
        if started.returncode != 0 or "error:" in start_output:
            return WorkflowResult(False, self._command_error("启动 Service 失败", started))

        start_deadline = time.monotonic() + timeout_seconds
        process = self._wait_for_process(start_deadline, running=True)
        if not process.running:
            return WorkflowResult(False, f"程序启动失败，未检测到 {APP_PACKAGE} 进程")
        return WorkflowResult(
            True,
            f"程序启动成功，userId={user_id}，旧 PID={before_pid}，新 PID={process.pid}",
        )

    def analyze_system_apk(self, timeout_seconds: float) -> WorkflowResult:
        if self.aapt2_path is None or not self.aapt2_path.is_file():
            return WorkflowResult(
                False,
                "未找到 aapt2.exe。请在“设备与工具路径”中配置 Android SDK "
                "build-tools 下的 aapt2.exe。",
            )

        self.progress(f"读取设备系统 APK：{SYSTEM_APK_PATH}")
        with tempfile.TemporaryDirectory(prefix="sgm_apk_analysis_") as directory:
            local_apk = Path(directory) / SYSTEM_APK_NAME
            pull_result = self._run(
                self.builder.pull(SYSTEM_APK_PATH, str(local_apk)),
                timeout=max(30, int(timeout_seconds)),
            )
            if pull_result.returncode != 0 or not local_apk.is_file():
                return WorkflowResult(
                    False,
                    self._command_error(
                        f"拉取 {SYSTEM_APK_PATH} 失败",
                        pull_result,
                    ),
                )

            apk_size = local_apk.stat().st_size
            apk_sha256 = _sha256(local_apk)
            self.progress(
                f"APK 拉取完成，大小={apk_size} bytes；使用 {self.aapt2_path} 解析资源"
            )
            dump_result = self._run(
                [str(self.aapt2_path), "dump", "resources", str(local_apk)],
                timeout=max(30, int(timeout_seconds)),
            )
            if dump_result.returncode != 0:
                return WorkflowResult(
                    False,
                    self._command_error("aapt2 解析 APK 资源失败", dump_result),
                )

            resource = parse_string_resource(
                dump_result.stdout,
                VERSION_MARKER_RESOURCE,
            )
            if resource is None:
                return WorkflowResult(
                    False,
                    f"APK 解析成功，但未找到 string/{VERSION_MARKER_RESOURCE}",
                )

            active_path = _first_package_path(
                self._read(self.builder.package_path(), timeout=20)
            )
            active_is_system = active_path == SYSTEM_APK_PATH
            zh_value = resource.value_for("zh-rCN") or "<未定义>"
            default_value = resource.value_for("default") or "<未定义>"
            active_note = (
                "当前运行路径就是该 system APK。"
                if active_is_system
                else "当前运行路径不是该 system APK；可能存在 /data/app 更新包覆盖。"
            )
            return WorkflowResult(
                True,
                "系统 APK 字符串资源分析完成\n"
                f"设备 APK：{SYSTEM_APK_PATH}\n"
                f"当前生效路径：{active_path or '<未读取到>'}\n"
                f"版本判断：{active_note}\n"
                f"APK 大小：{apk_size} bytes\n"
                f"APK SHA-256：{apk_sha256}\n"
                f"资源 ID：{resource.resource_id}\n"
                f"资源名称：string/{resource.name}\n"
                f"默认值：{default_value}\n"
                f"zh-rCN：{zh_value}\n"
                "XML 形式："
                f'<string name="{resource.name}">{zh_value}</string>',
            )

    def backup_and_replace_system_apk(
        self,
        local_apk: Path,
        backup_dir: Path,
        timeout_seconds: float,
    ) -> WorkflowResult:
        local_apk = local_apk.resolve()
        backup_dir = backup_dir.resolve()
        if not local_apk.is_file():
            return WorkflowResult(False, f"本地 APK 不存在：{local_apk}")
        if local_apk.suffix.lower() != ".apk":
            return WorkflowResult(False, f"选择的文件不是 APK：{local_apk}")

        deadline = time.monotonic() + timeout_seconds
        package_path_result = self._run_deployment_command(
            f"检查设备中的 {APP_PACKAGE} 安装路径",
            self.builder.package_path(),
            timeout=20,
        )
        if package_path_result.returncode != 0:
            return WorkflowResult(
                False,
                self._command_error("读取系统 APK 路径失败", package_path_result),
            )
        target_path = parse_package_apk_path(package_path_result.stdout)
        if not target_path:
            return WorkflowResult(
                False,
                "未找到 /system/app 或 /system/priv-app 下的 SGMDisplayMirror APK，"
                "已停止部署，避免覆盖错误文件",
            )

        backup_dir.mkdir(parents=True, exist_ok=True)
        safe_serial = re.sub(r"[^0-9A-Za-z._-]+", "_", self.builder.serial or "device")
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = backup_dir / f"SGMDisplayMirror_{safe_serial}_{timestamp}.apk"
        backup = self._run_deployment_command(
            f"先备份原 APK：{target_path} -> {backup_path}",
            self.builder.pull(target_path, str(backup_path)),
            timeout=120,
        )
        if backup.returncode != 0 or not backup_path.is_file() or backup_path.stat().st_size == 0:
            return WorkflowResult(
                False,
                self._command_error("原 APK 备份失败，未执行覆盖", backup),
            )
        backup_size = backup_path.stat().st_size
        self.progress(f"原 APK 备份完成，大小={backup_size} bytes")

        root_result = self._run_deployment_command(
            "执行 adb root",
            self.builder.adb_root(),
            timeout=30,
        )
        root_output = f"{root_result.stdout}\n{root_result.stderr}".lower()
        if root_result.returncode != 0 or "cannot run as root" in root_output:
            return self._deployment_failure("adb root 失败", root_result, backup_path)
        if not self._wait_until(deadline, lambda: self._device_state() == "device"):
            return WorkflowResult(False, f"adb root 后设备未重新上线；原 APK 已备份：{backup_path}")

        remount = self._run_deployment_command(
            "执行 adb remount，将 system 分区切换为可写",
            self.builder.remount(),
            timeout=60,
        )
        remount_output = f"{remount.stdout}\n{remount.stderr}".lower()
        if remount.returncode != 0 or "remount failed" in remount_output:
            return self._deployment_failure(
                "adb remount 失败；设备可能需要先执行 disable-verity 并重启",
                remount,
                backup_path,
            )

        push = self._run_deployment_command(
            f"推送新 APK 到临时目录：{APK_TEMP_PATH}",
            self.builder.push(str(local_apk), APK_TEMP_PATH),
            timeout=180,
        )
        if push.returncode != 0:
            return self._deployment_failure("推送新 APK 失败", push, backup_path)

        user_id = self._read(self.builder.current_user())
        if not user_id.isdigit():
            self._run(self.builder.remove_remote_file(APK_TEMP_PATH), timeout=10)
            return WorkflowResult(
                False,
                f"无法获取当前 Android userId，未覆盖系统 APK；原 APK 已备份：{backup_path}",
            )
        stopped = self._run_deployment_command(
            f"停止旧进程，userId={user_id}",
            self.builder.force_stop_app(user_id),
            timeout=20,
        )
        if stopped.returncode != 0:
            self._run(self.builder.remove_remote_file(APK_TEMP_PATH), timeout=10)
            return self._deployment_failure("停止旧应用进程失败", stopped, backup_path)

        steps = [
            ("覆盖系统 APK", self.builder.copy_remote_file(APK_TEMP_PATH, target_path)),
            ("设置 APK 所有者", self.builder.chown_remote_file(target_path)),
            ("设置 APK 权限", self.builder.chmod_remote_file(target_path)),
            ("恢复 SELinux 标签", self.builder.restorecon_remote_file(target_path)),
            ("同步文件系统", self.builder.sync_filesystem()),
        ]
        for title, command in steps:
            result = self._run_deployment_command(title, command, timeout=30)
            if result.returncode != 0:
                self._run(self.builder.remove_remote_file(APK_TEMP_PATH), timeout=10)
                return self._deployment_failure(f"{title}失败", result, backup_path)

        self._run(self.builder.remove_remote_file(APK_TEMP_PATH), timeout=10)
        remote_size_text = self._read(self.builder.remote_file_size(target_path))
        local_size = local_apk.stat().st_size
        if not remote_size_text.isdigit() or int(remote_size_text) != local_size:
            return WorkflowResult(
                False,
                "系统 APK 大小校验失败，暂不自动重启。"
                f"local={local_size}, remote={remote_size_text or '<unknown>'}；"
                f"原 APK 已备份：{backup_path}",
            )

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return WorkflowResult(False, f"部署超时；原 APK 已备份：{backup_path}")
        self.progress(f"新 APK 写入完成，大小={local_size} bytes，重启车机使系统包生效")
        reboot_result = self.reboot_and_verify(remaining)
        if not reboot_result.success:
            return WorkflowResult(
                False,
                f"APK 已写入但重启验证失败：{reboot_result.message}\n原 APK 备份：{backup_path}",
            )

        installed_path = parse_package_apk_path(self._read(self.builder.package_path()))
        if installed_path != target_path:
            return WorkflowResult(
                False,
                f"重启后包路径校验失败：expected={target_path}, actual={installed_path or '<empty>'}\n"
                f"原 APK 备份：{backup_path}",
            )
        return WorkflowResult(
            True,
            f"新 APK 已替换并生效\n设备路径：{target_path}\n"
            f"本地 APK：{local_apk}\n原 APK 备份：{backup_path}\n{reboot_result.message}",
        )

    def push_system_apk(
        self,
        local_apk: Path,
        timeout_seconds: float,
    ) -> WorkflowResult:
        local_apk = local_apk.resolve()
        if not local_apk.is_file():
            return WorkflowResult(False, f"本地 APK 不存在：{local_apk}")
        if local_apk.suffix.lower() != ".apk":
            return WorkflowResult(
                False,
                f"push 文件必须是 APK：{local_apk}",
            )

        try:
            with tempfile.TemporaryDirectory(
                prefix="sgm_display_mirror_push_"
            ) as staging_directory:
                staged_apk = Path(staging_directory) / SYSTEM_APK_NAME
                shutil.copy2(local_apk, staged_apk)
                if staged_apk.stat().st_size != local_apk.stat().st_size:
                    return WorkflowResult(False, "APK 临时改名后的文件大小校验失败")
                self.progress(
                    "准备 push APK："
                    f"source={local_apk}，staged={staged_apk.name}，"
                    f"size={staged_apk.stat().st_size} bytes"
                )
                return self._push_staged_system_apk(
                    local_apk,
                    staged_apk,
                    timeout_seconds,
                )
        except OSError as exc:
            return WorkflowResult(False, f"准备 APK 临时文件失败：{exc}")

    def _push_staged_system_apk(
        self,
        source_apk: Path,
        staged_apk: Path,
        timeout_seconds: float,
    ) -> WorkflowResult:

        deadline = time.monotonic() + timeout_seconds
        steps = [
            (
                "adb root",
                self.builder.adb_root(),
                30,
                ("cannot run as root",),
            ),
            (
                "adb remount",
                self.builder.remount(),
                60,
                ("remount failed", "not remounting"),
            ),
            (
                f"push {SYSTEM_APK_NAME}",
                self.builder.push(str(staged_apk), SYSTEM_APK_DIR),
                180,
                (),
            ),
            (
                "sync",
                self.builder.sync_filesystem(),
                30,
                (),
            ),
            (
                f"ls -l {SYSTEM_APK_DIR}/",
                self.builder.list_remote_directory(f"{SYSTEM_APK_DIR}/"),
                30,
                (),
            ),
        ]
        for index, (title, command, timeout, failure_markers) in enumerate(steps, start=1):
            if self._cancelled.is_set():
                return WorkflowResult(False, "快速 push 已取消")
            if time.monotonic() >= deadline:
                return WorkflowResult(False, "快速 push APK 超时")
            result, success = self._run_logged_command(
                index,
                len(steps),
                title,
                command,
                min(timeout, max(1, int(deadline - time.monotonic()))),
                failure_markers,
            )
            if not success:
                return WorkflowResult(
                    False,
                    f"第 {index} 步失败，已停止执行后续命令：{title}",
                )
            if index == 1 and not self._wait_until(
                deadline,
                lambda: self._device_state() == "device",
            ):
                return WorkflowResult(False, "adb root 后设备未重新上线")
            if index == len(steps) and SYSTEM_APK_NAME not in result.stdout:
                return WorkflowResult(
                    False,
                    f"目录检查成功，但输出中未找到 {SYSTEM_APK_NAME}",
                )

        return WorkflowResult(
            True,
            f"push 完成\n构建 APK：{source_apk}\n"
            f"push 文件名：{SYSTEM_APK_NAME}\n设备目录：{SYSTEM_APK_DIR}/\n"
            "文件系统已 sync；该流程未备份旧 APK、未重启车机。",
        )

    def check_process(self) -> ProcessCheckResult:
        pid = self._read(self.builder.app_pid())
        return ProcessCheckResult(bool(pid), pid)

    def _wait_for_device_offline(self, deadline: float) -> bool:
        offline_deadline = min(deadline, time.monotonic() + 45)
        return self._wait_until(
            offline_deadline,
            lambda: self._device_state() != "device",
        )

    def _wait_for_process(
        self,
        deadline: float,
        running: bool,
    ) -> ProcessCheckResult:
        last = ProcessCheckResult(False, "")
        while time.monotonic() < deadline:
            if self._cancelled.is_set():
                return last
            last = self.check_process()
            if last.running == running:
                return last
            time.sleep(self.poll_interval)
        return last

    def _wait_until(self, deadline: float, condition: Callable[[], bool]) -> bool:
        while time.monotonic() < deadline:
            if self._cancelled.is_set():
                return False
            if condition():
                return True
            time.sleep(self.poll_interval)
        return False

    def _device_state(self) -> str:
        return self._read(self.builder.device_state(), timeout=5)

    def _read(self, command: list[str], timeout: int = 10) -> str:
        result = self._run(command, timeout)
        return result.stdout.strip() if result.returncode == 0 else ""

    @staticmethod
    def _run(command: list[str], timeout: int) -> subprocess.CompletedProcess[str]:
        try:
            return subprocess.run(
                command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                creationflags=creation_flags(),
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return subprocess.CompletedProcess(command, 1, "", str(exc))

    @staticmethod
    def _command_error(prefix: str, result: subprocess.CompletedProcess[str]) -> str:
        detail = (result.stderr or result.stdout).strip() or f"exitCode={result.returncode}"
        return f"{prefix}：{detail}"

    def _deployment_failure(
        self,
        prefix: str,
        result: subprocess.CompletedProcess[str],
        backup_path: Path,
    ) -> WorkflowResult:
        return WorkflowResult(
            False,
            f"{self._command_error(prefix, result)}\n原 APK 已备份：{backup_path}",
        )

    def _run_deployment_command(
        self,
        title: str,
        command: list[str],
        timeout: int,
    ) -> subprocess.CompletedProcess[str]:
        self.progress(f"{title}\n$ {subprocess.list2cmdline(command)}")
        return self._run(command, timeout)

    def _run_logged_command(
        self,
        index: int,
        total: int,
        title: str,
        command: list[str],
        timeout: int,
        failure_markers: tuple[str, ...],
    ) -> tuple[subprocess.CompletedProcess[str], bool]:
        command_text = subprocess.list2cmdline(command)
        self.progress(f"[{index}/{total}] 开始：{title}\n$ {command_text}")
        result = self._run(command, timeout)
        combined_output = f"{result.stdout}\n{result.stderr}".lower()
        success = result.returncode == 0 and not any(
            marker in combined_output for marker in failure_markers
        )
        status = "成功" if success else "失败"
        stdout = result.stdout.strip() or "<empty>"
        stderr = result.stderr.strip() or "<empty>"
        self.progress(
            f"[{index}/{total}] {title}：{status}\n"
            f"exitCode={result.returncode}\n"
            f"stdout:\n{stdout}\n"
            f"stderr:\n{stderr}"
        )
        return result, success


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _first_package_path(output: str) -> str:
    for line in output.splitlines():
        line = line.strip()
        if line.startswith("package:"):
            return line.removeprefix("package:").strip()
    return ""
