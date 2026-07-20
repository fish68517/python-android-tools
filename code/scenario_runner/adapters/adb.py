from __future__ import annotations

import json
import shlex
from pathlib import Path
from typing import Any

from scenario_runner.adapters.base import Adapter
from scenario_runner.errors import AdapterError
from scenario_runner.models import CommandResult
from scenario_runner.process import run_process


class AdbAdapter(Adapter):
    def __init__(
        self,
        name: str,
        config: dict[str, Any],
        *,
        run_dir: Path,
        dry_run: bool = False,
    ) -> None:
        super().__init__(name, config, run_dir=run_dir, dry_run=dry_run)
        self.adb_path = str(config.get("adb_path", "adb"))
        self.serial = config.get("serial")
        self.default_timeout_seconds = float(config.get("timeout_seconds", 30))

    def adb_prefix(self) -> list[str]:
        command = [self.adb_path]
        if self.serial:
            command.extend(["-s", str(self.serial)])
        return command

    def run_adb(
        self,
        args: list[str],
        *,
        timeout_seconds: float | None = None,
        check: bool = True,
    ) -> CommandResult:
        command = self.adb_prefix() + [str(item) for item in args]
        if self.dry_run:
            return CommandResult(
                command=command,
                return_code=0,
                stdout=f"DRY-RUN: {format_command(command)}",
            )
        result = run_process(
            command,
            timeout_seconds=timeout_seconds or self.default_timeout_seconds,
        )
        if check and not result.succeeded:
            message = result.stderr.strip() or result.stdout.strip() or "unknown adb error"
            raise AdapterError(f"ADB command failed ({result.return_code}): {message}")
        return result

    def execute(self, params: dict[str, Any]) -> str:
        command = params.get("command", params.get("args"))
        if command is None:
            raise AdapterError(f"Adapter '{self.name}' requires 'command' or 'args'")
        args = normalize_args(command)
        timeout_seconds = params.get("timeout_seconds")
        result = self.run_adb(args, timeout_seconds=timeout_seconds)
        return merge_output(result)

    def query(self, params: dict[str, Any]) -> str:
        return self.execute(params)

    def doctor(self) -> list[dict[str, str]]:
        checks: list[dict[str, str]] = []
        version = self.run_adb(["version"], check=False)
        checks.append(
            {
                "name": f"{self.name}: adb executable",
                "status": "PASS" if version.succeeded else "FAIL",
                "detail": (version.stdout or version.stderr).strip(),
            }
        )
        if not version.succeeded:
            return checks

        devices = self.run_adb(["devices"], check=False)
        device_lines = [
            line
            for line in devices.stdout.splitlines()[1:]
            if line.strip() and "\tdevice" in line
        ]
        if self.serial:
            connected = any(line.split("\t", 1)[0] == str(self.serial) for line in device_lines)
            detail = f"serial={self.serial}; connected={connected}"
        else:
            connected = len(device_lines) == 1
            detail = (
                f"connected devices={len(device_lines)}; "
                "set serial when more than one device is connected"
            )
        checks.append(
            {
                "name": f"{self.name}: target device",
                "status": "PASS" if connected else "FAIL",
                "detail": detail,
            }
        )
        return checks


class AndroidBroadcastAdapter(AdbAdapter):
    def send(self, params: dict[str, Any]) -> str:
        action = params.get("action")
        if not action:
            raise AdapterError("android_broadcast send requires 'action'")
        args = ["shell", "am", "broadcast", "-a", str(action)]
        if params.get("component"):
            args.extend(["-n", str(params["component"])])
        if params.get("package"):
            args.extend(["-p", str(params["package"])])
        for category in _as_list(params.get("categories")):
            args.extend(["-c", str(category)])
        for key, value in params.get("extras", {}).items():
            args.extend(_broadcast_extra(str(key), value))
        if "payload" in params:
            payload = params["payload"]
            if not isinstance(payload, str):
                payload = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
            args.extend(["--es", "payload", payload])
        result = self.run_adb(args, timeout_seconds=params.get("timeout_seconds"))
        return merge_output(result)

    def execute(self, params: dict[str, Any]) -> str:
        return self.send(params)


class AndroidContentAdapter(AdbAdapter):
    def send(self, params: dict[str, Any]) -> str:
        operation = str(params.get("operation", "update"))
        return self._content(operation, params)

    def query(self, params: dict[str, Any]) -> str:
        return self._content("query", params)

    def execute(self, params: dict[str, Any]) -> str:
        operation = str(params.get("operation", "query"))
        return self._content(operation, params)

    def _content(self, operation: str, params: dict[str, Any]) -> str:
        if operation not in {"query", "insert", "update", "delete", "call"}:
            raise AdapterError(f"Unsupported content operation: {operation}")
        uri = params.get("uri")
        if operation != "call" and not uri:
            raise AdapterError(f"content {operation} requires 'uri'")
        args = ["shell", "content", operation]
        if uri:
            args.extend(["--uri", str(uri)])
        for projection in _as_list(params.get("projection")):
            args.extend(["--projection", str(projection)])
        if params.get("where"):
            args.extend(["--where", str(params["where"])])
        if params.get("sort"):
            args.extend(["--sort", str(params["sort"])])
        for binding in _as_list(params.get("bind")):
            args.extend(["--bind", str(binding)])
        for key, value in params.get("values", {}).items():
            args.extend(["--bind", _content_binding(str(key), value)])
        if operation == "call":
            for option in ("authority", "method", "arg"):
                if params.get(option) is not None:
                    args.extend([f"--{option}", str(params[option])])
        result = self.run_adb(args, timeout_seconds=params.get("timeout_seconds"))
        return merge_output(result)


def normalize_args(command: str | list[Any]) -> list[str]:
    if isinstance(command, list):
        return [str(item) for item in command]
    if not isinstance(command, str):
        raise AdapterError("ADB command must be a string or a list")
    tokens = shlex.split(command, posix=False)
    return [_strip_matching_quotes(token) for token in tokens]


def format_command(command: list[str]) -> str:
    return subprocess_list2cmdline(command)


def subprocess_list2cmdline(command: list[str]) -> str:
    # Kept local so reports use Windows-compatible quoting on every host.
    import subprocess

    return subprocess.list2cmdline(command)


def merge_output(result: CommandResult) -> str:
    return "\n".join(part.strip() for part in (result.stdout, result.stderr) if part.strip())


def _strip_matching_quotes(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        return value[1:-1]
    return value


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _broadcast_extra(key: str, value: Any) -> list[str]:
    if isinstance(value, bool):
        return ["--ez", key, str(value).lower()]
    if isinstance(value, int):
        return ["--ei", key, str(value)]
    if isinstance(value, float):
        return ["--ef", key, str(value)]
    if isinstance(value, (dict, list)):
        return ["--es", key, json.dumps(value, ensure_ascii=False, separators=(",", ":"))]
    return ["--es", key, str(value)]


def _content_binding(key: str, value: Any) -> str:
    if value is None:
        return f"{key}:n:"
    if isinstance(value, bool):
        return f"{key}:b:{str(value).lower()}"
    if isinstance(value, int):
        return f"{key}:i:{value}"
    if isinstance(value, float):
        return f"{key}:f:{value}"
    return f"{key}:s:{value}"
