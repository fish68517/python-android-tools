from __future__ import annotations

import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


RESOURCE_HEADER = re.compile(
    r"^\s*resource\s+(?P<resource_id>0x[0-9a-fA-F]+)\s+"
    r"string/(?P<name>[A-Za-z0-9_.-]+)\s*$"
)
RESOURCE_VALUE = re.compile(r'^\s*\((?P<config>[^)]*)\)\s+"(?P<value>.*)"\s*$')


@dataclass(frozen=True)
class StringResource:
    resource_id: str
    name: str
    values: dict[str, str]

    def value_for(self, config: str) -> str:
        return self.values.get(config, "")


def parse_string_resource(output: str, resource_name: str) -> StringResource | None:
    """Parse one string resource block from `aapt2 dump resources` output."""
    resource_id = ""
    values: dict[str, str] = {}
    reading_target = False

    for line in output.splitlines():
        header = RESOURCE_HEADER.match(line)
        if header:
            if reading_target:
                break
            reading_target = header.group("name") == resource_name
            if reading_target:
                resource_id = header.group("resource_id")
            continue
        if not reading_target:
            continue
        value = RESOURCE_VALUE.match(line)
        if value:
            values[value.group("config") or "default"] = value.group("value")

    if not resource_id:
        return None
    return StringResource(resource_id, resource_name, values)


def discover_aapt2(configured_path: str = "", search_roots: Iterable[Path] = ()) -> Path | None:
    configured = Path(configured_path).expanduser() if configured_path else None
    if configured and configured.is_file():
        return configured.resolve()

    path_command = shutil.which("aapt2")
    if path_command:
        return Path(path_command).resolve()

    sdk_roots: list[Path] = []
    for variable in ("ANDROID_SDK_ROOT", "ANDROID_HOME"):
        value = os.environ.get(variable)
        if value:
            sdk_roots.append(Path(value))

    for root in search_roots:
        resolved_root = Path(root).resolve()
        for directory in (resolved_root, *resolved_root.parents):
            local_properties = directory / "local.properties"
            sdk_dir = _read_sdk_dir(local_properties)
            if sdk_dir:
                sdk_roots.append(sdk_dir)

    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        sdk_roots.append(Path(local_app_data) / "Android" / "Sdk")

    seen: set[Path] = set()
    for sdk_root in sdk_roots:
        try:
            normalized = sdk_root.expanduser().resolve()
        except OSError:
            continue
        if normalized in seen:
            continue
        seen.add(normalized)
        candidate = _latest_build_tool(normalized, "aapt2.exe" if os.name == "nt" else "aapt2")
        if candidate:
            return candidate
    return None


def _read_sdk_dir(local_properties: Path) -> Path | None:
    if not local_properties.is_file():
        return None
    try:
        lines = local_properties.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    for line in lines:
        if not line.startswith("sdk.dir="):
            continue
        value = line.split("=", 1)[1].strip()
        value = value.replace(r"\:", ":").replace(r"\\", "\\")
        return Path(value)
    return None


def _latest_build_tool(sdk_root: Path, executable_name: str) -> Path | None:
    build_tools = sdk_root / "build-tools"
    if not build_tools.is_dir():
        return None
    candidates = [
        directory / executable_name
        for directory in build_tools.iterdir()
        if directory.is_dir() and (directory / executable_name).is_file()
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda path: _version_key(path.parent.name)).resolve()


def _version_key(version: str) -> tuple[tuple[int, object], ...]:
    parts = re.split(r"([0-9]+)", version)
    return tuple(
        (0, int(part)) if part.isdigit() else (1, part.lower())
        for part in parts
        if part
    )
