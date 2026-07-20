from __future__ import annotations

from pathlib import Path
from typing import Any

from scenario_runner.adapters.adb import (
    AdbAdapter,
    AndroidBroadcastAdapter,
    AndroidContentAdapter,
)
from scenario_runner.adapters.base import Adapter
from scenario_runner.adapters.logcat import LogcatAdapter
from scenario_runner.errors import AdapterError


ADAPTER_CLASSES: dict[str, type[Adapter]] = {
    "adb_shell": AdbAdapter,
    "adb_logcat": LogcatAdapter,
    "android_broadcast": AndroidBroadcastAdapter,
    "android_content": AndroidContentAdapter,
}


class AdapterManager:
    def __init__(
        self,
        configs: dict[str, dict[str, Any]],
        *,
        run_dir: Path,
        dry_run: bool = False,
    ) -> None:
        self.adapters: dict[str, Adapter] = {}
        self.types: dict[str, str] = {}
        for name, config in configs.items():
            adapter_type = str(config["type"])
            adapter_class = ADAPTER_CLASSES[adapter_type]
            self.adapters[name] = adapter_class(
                name,
                config,
                run_dir=run_dir,
                dry_run=dry_run,
            )
            self.types[name] = adapter_type

    def open_all(self) -> None:
        opened: list[Adapter] = []
        try:
            for adapter in self.adapters.values():
                adapter.open()
                opened.append(adapter)
        except Exception:
            for adapter in reversed(opened):
                adapter.close()
            raise

    def close_all(self) -> None:
        errors: list[str] = []
        for adapter in reversed(list(self.adapters.values())):
            try:
                adapter.close()
            except Exception as error:  # Cleanup should not hide the scenario result.
                errors.append(f"{adapter.name}: {error}")
        if errors:
            raise AdapterError("Adapter cleanup failed: " + "; ".join(errors))

    def get(self, name: str | None, *, action: str) -> Adapter:
        if name:
            try:
                return self.adapters[name]
            except KeyError as error:
                raise AdapterError(f"Unknown adapter: {name}") from error

        preferred_type = {
            "adb": "adb_shell",
            "assert_log": "adb_logcat",
            "assert_order": "adb_logcat",
        }.get(action)
        candidates = [
            adapter
            for adapter_name, adapter in self.adapters.items()
            if preferred_type is None or self.types[adapter_name] == preferred_type
        ]
        if len(candidates) == 1:
            return candidates[0]
        if not candidates:
            raise AdapterError(
                f"No adapter is available for action '{action}'; specify adapter explicitly"
            )
        raise AdapterError(
            f"Multiple adapters are available for action '{action}'; specify adapter explicitly"
        )

    def logcat(self, name: str | None, *, action: str) -> LogcatAdapter:
        adapter = self.get(name, action=action)
        if not isinstance(adapter, LogcatAdapter):
            raise AdapterError(
                f"Action '{action}' requires an adb_logcat adapter, got '{adapter.name}'"
            )
        return adapter
