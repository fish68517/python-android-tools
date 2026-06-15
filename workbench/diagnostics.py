from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

from .constants import SYSTEM_APK_DIR, SYSTEM_APK_NAME, SYSTEM_APK_PATH


DISPLAY_HEADER = re.compile(r"^\s*Display\s+#?(\d+)", re.IGNORECASE)
DISPLAY_ID = re.compile(r"\bdisplayId[=:]\s*(\d+)", re.IGNORECASE)
ACTIVITY_COMPONENT = re.compile(
    r"(?P<component>[A-Za-z0-9_.$-]+/[A-Za-z0-9_.$-]+)"
)
ACTIVITY_RECORD = re.compile(
    r"ActivityRecord\{(?P<token>[A-Za-z0-9]+)\s+[^}]*?\s"
    r"(?P<component>[A-Za-z0-9_.$-]+/[A-Za-z0-9_.$-]+)\s+t\d+"
)
RESOLVED_ACTIVITY = re.compile(
    r"\bmActivityComponent=(?P<component>[A-Za-z0-9_.$-]+/[A-Za-z0-9_.$-]+)"
)

TOP_ACTIVITY_MARKERS = (
    "mResumedActivity:",
    "topResumedActivity=",
    "topActivity=",
)

MARKER_PRIORITY = {
    marker: priority
    for priority, marker in enumerate(TOP_ACTIVITY_MARKERS)
}


def summarize_top_activities(output: str) -> str:
    """Extract framework and resolved activities per display from dumpsys."""
    current_display: str | None = None
    current_record_token: str | None = None
    resolved_components: dict[str, str] = {}
    candidates: dict[str, tuple[int, int, str, str, str | None]] = {}

    for line_index, raw_line in enumerate(output.splitlines()):
        line = raw_line.strip()
        header_match = DISPLAY_HEADER.search(line)
        if header_match:
            current_display = header_match.group(1)

        record_match = ACTIVITY_RECORD.search(line)
        if record_match:
            current_record_token = record_match.group("token")

        resolved_match = RESOLVED_ACTIVITY.search(line)
        if resolved_match and current_record_token:
            resolved_components[current_record_token] = resolved_match.group("component")

        if not any(marker in line for marker in TOP_ACTIVITY_MARKERS):
            continue

        component_match = ACTIVITY_COMPONENT.search(line)
        if not component_match:
            continue

        display_match = DISPLAY_ID.search(line)
        display_id = (
            display_match.group(1)
            if display_match
            else current_display or "unknown"
        )
        marker = next(marker for marker in TOP_ACTIVITY_MARKERS if marker in line)
        candidate = (
            MARKER_PRIORITY[marker],
            line_index,
            marker.rstrip(":="),
            component_match.group("component"),
            record_match.group("token") if record_match else None,
        )
        previous = candidates.get(display_id)
        if previous is None or candidate[:2] < previous[:2]:
            candidates[display_id] = candidate

    if not candidates:
        return (
            "未从 dumpsys activity activities 中识别到 topActivity。\n"
            "请使用“dumpsys activity”查看完整输出。"
        )

    rows = []
    alias_count = 0
    for display_id, (_, _, source, component, token) in candidates.items():
        resolved_component = resolved_components.get(token or "", component)
        if resolved_component != component:
            alias_count += 1
        rows.append((display_id, source, component, resolved_component))
    rows.sort(key=lambda item: _display_sort_key(item[0]))
    lines = [
        "displayId | source | frameworkTop | resolvedActivity",
        "-" * 132,
    ]
    lines.extend(
        f"{display_id:>9} | {source:<20} | {component} | {resolved_component}"
        for display_id, source, component, resolved_component in rows
    )
    if alias_count:
        lines.extend(
            [
                "",
                "说明：frameworkTop 是 Framework 对外返回的顶层组件；",
                "resolvedActivity 来自同一 ActivityRecord.mActivityComponent。",
                "当页面由 activity-alias、车机媒体壳层、Fragment 或 SDK 承载时，",
                "界面业务名称可能是 QQ 音乐，但不会出现独立的 com.tencent... Activity。",
            ]
        )
    return "\n".join(lines)


def _display_sort_key(display_id: str) -> tuple[int, str]:
    if display_id.isdigit():
        return int(display_id), ""
    return 2**31 - 1, display_id


def system_apk_adb_commands(
    template_path: str | Path | None = None,
    local_apk: str = r"E:\SGMDisplayMirror\presentation\build\outputs\apk\buick\debug\SGMDisplayMirror-buick.apk",
) -> str:
    """Read and render the editable, display-only ADB command template."""
    configured_path = _resolve_adb_template_path(template_path)
    if not configured_path.is_file():
        bundled_path = _bundled_adb_template()
        if bundled_path.is_file() and bundled_path != configured_path:
            try:
                configured_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(bundled_path, configured_path)
            except OSError as exc:
                return f"无法创建 ADB 指令模板：{configured_path}\n{exc}"
    try:
        template = configured_path.read_text(encoding="utf-8")
    except OSError as exc:
        return f"无法读取 ADB 指令模板：{configured_path}\n{exc}"

    replacements = {
        "{LOCAL_APK}": local_apk,
        "{SYSTEM_APK_DIR}": SYSTEM_APK_DIR,
        "{SYSTEM_APK_NAME}": SYSTEM_APK_NAME,
        "{SYSTEM_APK_PATH}": SYSTEM_APK_PATH,
    }
    for placeholder, value in replacements.items():
        template = template.replace(placeholder, value)
    return f"指令模板：{configured_path}\n\n{template.rstrip()}"


def _bundled_adb_template() -> Path:
    bundle_root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
    return bundle_root / "adb_commands.txt"


def _resolve_adb_template_path(template_path: str | Path | None) -> Path:
    if template_path is None:
        return _bundled_adb_template()

    configured_path = Path(template_path)
    # When the frozen EXE runs from `dist`, prefer the editable repo-level
    # template one directory above so source changes take effect immediately.
    if getattr(sys, "frozen", False) and configured_path.parent.name.lower() == "dist":
        repo_level_template = configured_path.parent.parent / configured_path.name
        if repo_level_template.is_file():
            return repo_level_template
    return configured_path
