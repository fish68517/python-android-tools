from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any


DEFAULT_CONFIG: dict[str, Any] = {
    "adb_path": "adb",
    "scrcpy_path": "scrcpy",
    "aapt2_path": "",
    "default_serial": "",
    "device_reboot_timeout_seconds": 300,
    "app_start_timeout_seconds": 60,
    "device_poll_interval_seconds": 2,
    "apk_path": r"E:\SGMDisplayMirror\presentation\build\outputs\apk\buick\debug\SGMDisplayMirror.apk",
    "apk_push_timeout_seconds": 180,
    "apk_analysis_timeout_seconds": 120,
    "display_presets": [
        {"name": "中控屏", "display_id": 0},
        {"name": "副驾娱乐屏", "display_id": 4},
        {"name": "后舱/吸顶屏", "display_id": 5},
        {"name": "HUD", "display_id": 6},
    ],
    "logcat_filters": [
        "PatacMirrorViewModel",
        "PatacActivityControl",
        "PatacMirrorSurfaceViewModel",
        "PatacSurfaceView",
        "TaskUtils",
        "WindowDisplayUtils",
        "WindowManagerUtil",
        "PatacBaseManager",
        "DebugMirrorProvider",
        "DebugMirrorBootstrap",
    ],
}


class WorkbenchConfig:
    def __init__(self, root: Path):
        self.root = root
        self.path = root / "config.json"
        self.example_path = root / "config.example.json"
        self.data = self.load()

    def load(self) -> dict[str, Any]:
        source = self.path if self.path.exists() else self.example_path
        if not source.exists():
            return deepcopy(DEFAULT_CONFIG)
        data = deepcopy(DEFAULT_CONFIG)
        data.update(json.loads(source.read_text(encoding="utf-8")))
        return data

    def save(self, data: dict[str, Any]) -> None:
        self.path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        self.data = data
