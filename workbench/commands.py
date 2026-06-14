from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from .constants import APP_PACKAGE, APP_SERVICE, DEBUG_ACTION, DEBUG_RECEIVER
from .diagnostics import summarize_top_activities


OutputTransform = Callable[[str], str]


@dataclass(frozen=True)
class CommandRequest:
    title: str
    argv: list[str]
    timeout: int = 30
    output_transform: OutputTransform | None = None


class ToolCommandBuilder:
    def __init__(self, adb_path: str, scrcpy_path: str, serial: str):
        self.adb_path = adb_path or "adb"
        self.scrcpy_path = scrcpy_path or "scrcpy"
        self.serial = serial

    def adb(self, *args: str) -> list[str]:
        command = [self.adb_path]
        if self.serial:
            command.extend(["-s", self.serial])
        command.extend(args)
        return command

    def scrcpy(self, *args: str) -> list[str]:
        command = [self.scrcpy_path]
        if self.serial:
            command.extend(["-s", self.serial])
        command.extend(args)
        return command

    def dumpsys_display(self) -> CommandRequest:
        return CommandRequest(
            "dumpsys display",
            self.adb("shell", "dumpsys", "display"),
            timeout=60,
        )

    def dumpsys_activity(self) -> CommandRequest:
        return CommandRequest(
            "dumpsys activity",
            self.adb("shell", "dumpsys", "activity", "activities"),
            timeout=60,
        )

    def dumpsys_window(self) -> CommandRequest:
        return CommandRequest(
            "dumpsys window",
            self.adb("shell", "dumpsys", "window", "displays"),
            timeout=60,
        )

    def dump_top_activity(self) -> CommandRequest:
        return CommandRequest(
            "dump topActivity",
            self.adb("shell", "dumpsys", "activity", "activities"),
            timeout=60,
            output_transform=summarize_top_activities,
        )

    def logcat(self) -> list[str]:
        return self.adb("logcat")

    def reboot_device(self) -> list[str]:
        return self.adb("reboot")

    def device_state(self) -> list[str]:
        return self.adb("get-state")

    def boot_completed(self) -> list[str]:
        return self.adb("shell", "getprop", "sys.boot_completed")

    def app_pid(self) -> list[str]:
        return self.adb("shell", "pidof", APP_PACKAGE)

    def current_user(self) -> list[str]:
        return self.adb("shell", "am", "get-current-user")

    def package_path(self) -> list[str]:
        return self.adb("shell", "pm", "path", APP_PACKAGE)

    def adb_root(self) -> list[str]:
        return self.adb("root")

    def remount(self) -> list[str]:
        return self.adb("remount")

    def pull(self, remote_path: str, local_path: str) -> list[str]:
        return self.adb("pull", remote_path, local_path)

    def push(self, local_path: str, remote_path: str) -> list[str]:
        return self.adb("push", local_path, remote_path)

    def copy_remote_file(self, source_path: str, target_path: str) -> list[str]:
        return self.adb("shell", "cp", source_path, target_path)

    def chown_remote_file(self, path: str) -> list[str]:
        return self.adb("shell", "chown", "root:root", path)

    def chmod_remote_file(self, path: str) -> list[str]:
        return self.adb("shell", "chmod", "0644", path)

    def restorecon_remote_file(self, path: str) -> list[str]:
        return self.adb("shell", "restorecon", "-v", path)

    def remote_file_size(self, path: str) -> list[str]:
        return self.adb("shell", "stat", "-c", "%s", path)

    def remove_remote_file(self, path: str) -> list[str]:
        return self.adb("shell", "rm", "-f", path)

    def sync_filesystem(self) -> list[str]:
        return self.adb("shell", "sync")

    def list_remote_directory(self, path: str) -> list[str]:
        return self.adb("shell", "ls", "-l", path)

    def force_stop_app(self, user_id: str) -> list[str]:
        return self.adb(
            "shell",
            "am",
            "force-stop",
            "--user",
            user_id,
            APP_PACKAGE,
        )

    def start_app_service(self, user_id: str) -> list[str]:
        return self.adb(
            "shell",
            "am",
            "startservice",
            "--user",
            user_id,
            "-n",
            APP_SERVICE,
        )

    def debug_broadcast(
        self,
        cmd: str,
        extra_args: list[str] | None = None,
    ) -> CommandRequest:
        component = f"{APP_PACKAGE}/{DEBUG_RECEIVER}"
        command = self.adb(
            "shell",
            "am",
            "broadcast",
            "-a",
            DEBUG_ACTION,
            "-n",
            component,
            "--es",
            "cmd",
            cmd,
        )
        if extra_args:
            command.extend(extra_args)
        return CommandRequest(f"debug {cmd}", command)

    def inspect_debug_receiver(self) -> CommandRequest:
        return CommandRequest(
            "检查 debug-mirror-provider",
            self.adb("shell", "dumpsys", "package", APP_PACKAGE),
            timeout=60,
        )
