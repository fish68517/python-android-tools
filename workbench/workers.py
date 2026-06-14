from __future__ import annotations

import os
import subprocess
from pathlib import Path

from PyQt6.QtCore import QThread, pyqtSignal

from .commands import CommandRequest


def creation_flags() -> int:
    return subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


class CommandWorker(QThread):
    finished_text = pyqtSignal(str, str)

    def __init__(self, request: CommandRequest):
        super().__init__()
        self.request = request

    def run(self) -> None:
        try:
            result = subprocess.run(
                self.request.argv,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self.request.timeout,
                creationflags=creation_flags(),
            )
            output = result.stdout
            if result.stderr:
                output += ("\n" if output else "") + result.stderr
            output = output.strip()
            if self.request.output_transform:
                output = self.request.output_transform(output)
            self.finished_text.emit(self.request.title, output)
        except Exception as exc:
            self.finished_text.emit(self.request.title, f"ERROR: {exc}")


class LogcatWorker(QThread):
    line_received = pyqtSignal(str)
    stopped = pyqtSignal()

    def __init__(self, command: list[str], filters: list[str]):
        super().__init__()
        self.command = command
        self.filters = [item for item in filters if item]
        self.process: subprocess.Popen[str] | None = None
        self.running = True

    def run(self) -> None:
        try:
            self.process = subprocess.Popen(
                self.command,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=creation_flags(),
            )
            if self.process.stdout is None:
                return
            for line in self.process.stdout:
                if not self.running:
                    break
                if not self.filters or any(item in line for item in self.filters):
                    self.line_received.emit(line.rstrip())
        except Exception as exc:
            self.line_received.emit(f"ERROR: {exc}")
        finally:
            self.stop()
            self.stopped.emit()

    def stop(self) -> None:
        self.running = False
        if self.process and self.process.poll() is None:
            self.process.terminate()


class DeviceWorkflowWorker(QThread):
    progress = pyqtSignal(str)
    completed = pyqtSignal(str, bool, str)

    REBOOT_DEVICE = "reboot_device"
    RESTART_APP = "restart_app"
    DEPLOY_APK = "deploy_apk"
    PUSH_APK = "push_apk"
    ANALYZE_APK = "analyze_apk"

    def __init__(
        self,
        operation: str,
        controller,
        timeout_seconds: float,
        local_apk: Path | None = None,
        backup_dir: Path | None = None,
    ):
        super().__init__()
        self.operation = operation
        self.controller = controller
        self.timeout_seconds = timeout_seconds
        self.local_apk = local_apk
        self.backup_dir = backup_dir

    def run(self) -> None:
        try:
            if self.operation == self.REBOOT_DEVICE:
                result = self.controller.reboot_and_verify(self.timeout_seconds)
            elif self.operation == self.RESTART_APP:
                result = self.controller.force_restart_app(self.timeout_seconds)
            elif self.operation == self.DEPLOY_APK:
                if self.local_apk is None or self.backup_dir is None:
                    raise ValueError("APK deployment paths are required")
                result = self.controller.backup_and_replace_system_apk(
                    self.local_apk,
                    self.backup_dir,
                    self.timeout_seconds,
                )
            elif self.operation == self.PUSH_APK:
                if self.local_apk is None:
                    raise ValueError("Quick push APK path is required")
                result = self.controller.push_system_apk(
                    self.local_apk,
                    self.timeout_seconds,
                )
            elif self.operation == self.ANALYZE_APK:
                result = self.controller.analyze_system_apk(self.timeout_seconds)
            else:
                raise ValueError(f"Unknown device workflow: {self.operation}")
            self.completed.emit(self.operation, result.success, result.message)
        except Exception as exc:
            self.completed.emit(self.operation, False, f"工作流异常：{exc}")

    def stop(self) -> None:
        self.controller.cancel()
