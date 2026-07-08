from __future__ import annotations

import os
import re
import shutil
import subprocess
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


RESOURCE_HEADER = re.compile(
    r"^\s*resource\s+(?P<resource_id>0x[0-9a-fA-F]+)\s+"
    r"string/(?P<name>[A-Za-z0-9_.-]+)\s*$"
)
RESOURCE_VALUE = re.compile(r'^\s*\((?P<config>[^)]*)\)\s+"(?P<value>.*)"\s*$')
BADGING_PACKAGE = re.compile(
    r"^package:\s+name='(?P<name>[^']*)'"
    r"(?:\s+versionCode='(?P<version_code>[^']*)')?"
    r"(?:\s+versionName='(?P<version_name>[^']*)')?"
)
BADGING_MIN_SDK = re.compile(r"^minSdkVersion:'(?P<value>[^']*)'$")
BADGING_TARGET_SDK = re.compile(r"^targetSdkVersion:'(?P<value>[^']*)'$")
BADGING_APP_LABEL = re.compile(r"^application-label:'(?P<value>[^']*)'$")
XML_ELEMENT = re.compile(r"^\s*E:\s+(?P<name>[^\s(]+)(?:\s+\(line=(?P<line>\d+)\))?$")
XML_ATTRIBUTE = re.compile(
    r"^\s*A:\s+(?P<attribute>.+?)=\@(?P<resource_id>0x[0-9a-fA-F]+)(?:\s|$)"
)


@dataclass(frozen=True)
class StringResource:
    resource_id: str
    name: str
    values: dict[str, str]

    def value_for(self, config: str) -> str:
        return self.values.get(config, "")


@dataclass(frozen=True)
class ApkBadgingInfo:
    package_name: str
    version_code: str
    version_name: str
    min_sdk_version: str
    target_sdk_version: str
    application_label: str


@dataclass(frozen=True)
class XmlReference:
    file_path: str
    element_name: str
    line_number: str
    attribute_name: str
    raw_line: str


def parse_string_resource(output: str, resource_name: str) -> StringResource | None:
    for resource in parse_string_resources(output):
        if resource.name == resource_name:
            return resource
    return None


def parse_string_resources(output: str) -> list[StringResource]:
    resources: list[StringResource] = []
    current_id = ""
    current_name = ""
    current_values: dict[str, str] = {}

    for line in output.splitlines():
        header = RESOURCE_HEADER.match(line)
        if header:
            if current_id:
                resources.append(StringResource(current_id, current_name, current_values))
            current_id = header.group("resource_id")
            current_name = header.group("name")
            current_values = {}
            continue
        if not current_id:
            continue
        value = RESOURCE_VALUE.match(line)
        if value:
            current_values[value.group("config") or "default"] = value.group("value")

    if current_id:
        resources.append(StringResource(current_id, current_name, current_values))
    return resources


def parse_badging_info(output: str) -> ApkBadgingInfo:
    package_name = ""
    version_code = ""
    version_name = ""
    min_sdk_version = ""
    target_sdk_version = ""
    application_label = ""

    for line in output.splitlines():
        line = line.strip()
        package = BADGING_PACKAGE.match(line)
        if package:
            package_name = package.group("name") or ""
            version_code = package.group("version_code") or ""
            version_name = package.group("version_name") or ""
            continue
        min_sdk = BADGING_MIN_SDK.match(line)
        if min_sdk:
            min_sdk_version = min_sdk.group("value")
            continue
        target_sdk = BADGING_TARGET_SDK.match(line)
        if target_sdk:
            target_sdk_version = target_sdk.group("value")
            continue
        app_label = BADGING_APP_LABEL.match(line)
        if app_label and not application_label:
            application_label = app_label.group("value")

    return ApkBadgingInfo(
        package_name=package_name,
        version_code=version_code,
        version_name=version_name,
        min_sdk_version=min_sdk_version,
        target_sdk_version=target_sdk_version,
        application_label=application_label,
    )


def extract_resource_name(query: str) -> str:
    text = query.strip()
    if not text:
        return ""
    for pattern in (
        r"<string\s+name\s*=\s*\"([A-Za-z0-9_.-]+)\"",
        r"<string\s+name\s*=\s*'([A-Za-z0-9_.-]+)'",
        r"string/([A-Za-z0-9_.-]+)",
    ):
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            return match.group(1)
    if re.fullmatch(r"[A-Za-z0-9_.-]+", text) and any(
        marker in text for marker in ("_", "-", ".")
    ):
        return text
    return ""


def discover_aapt2(
    configured_path: str = "",
    search_roots: Iterable[Path] = (),
) -> Path | None:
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
        candidate = _latest_build_tool(
            normalized,
            "aapt2.exe" if os.name == "nt" else "aapt2",
        )
        if candidate:
            return candidate
    return None


def analyze_local_apk(aapt2_path: Path, apk_path: Path, query: str) -> str:
    resolved_aapt2 = aapt2_path.resolve()
    resolved_apk = apk_path.resolve()
    if not resolved_aapt2.is_file():
        raise FileNotFoundError(f"找不到 aapt2.exe：{resolved_aapt2}")
    if not resolved_apk.is_file():
        raise FileNotFoundError(f"找不到 APK：{resolved_apk}")

    badging_output = _run_aapt2_dump(resolved_aapt2, "badging", resolved_apk)
    badging = parse_badging_info(badging_output)
    header = [
        "本地 APK 分析完成",
        f"APK 路径：{resolved_apk}",
        f"包名：{badging.package_name or '<未读取到>'}",
        f"版本号：{badging.version_name or '<未读取到>'}",
        f"versionCode：{badging.version_code or '<未读取到>'}",
        f"应用名：{badging.application_label or '<未读取到>'}",
        f"minSdkVersion：{badging.min_sdk_version or '<未读取到>'}",
        f"targetSdkVersion：{badging.target_sdk_version or '<未读取到>'}",
    ]

    normalized_query = query.strip()
    if not normalized_query:
        return "\n".join([*header, "分析项：基础信息"])

    resources_output = _run_aapt2_dump(resolved_aapt2, "resources", resolved_apk)
    header.append(f"分析项：{normalized_query}")

    explicit_resource_name = extract_resource_name(normalized_query)
    if explicit_resource_name:
        resource = parse_string_resource(resources_output, explicit_resource_name)
        if resource is None:
            return "\n".join(
                [*header, f"未找到资源：string/{explicit_resource_name}"]
            )
        references = _find_resource_references(
            resolved_aapt2,
            resolved_apk,
            [resource.resource_id],
        )
        return _render_string_resource_report(
            header,
            [resource],
            references,
            include_match_summary=False,
        )

    string_resources = parse_string_resources(resources_output)
    matched_resources = _find_matching_string_resources(string_resources, normalized_query)
    if matched_resources:
        inspected_resources = matched_resources[:5]
        references = _find_resource_references(
            resolved_aapt2,
            resolved_apk,
            [resource.resource_id for resource in inspected_resources],
        )
        return _render_string_resource_report(
            header,
            inspected_resources,
            references,
            include_match_summary=True,
            total_matches=len(matched_resources),
        )

    badging_matches = _find_matches(badging_output, normalized_query)
    if badging_matches:
        return "\n".join([*header, "匹配结果：", *badging_matches])

    resource_matches = _find_matches(resources_output, normalized_query)
    if resource_matches:
        return "\n".join([*header, "匹配结果：", *resource_matches])

    return "\n".join(
        [
            *header,
            "未找到匹配内容。",
            "可尝试输入：<string name=\"three_fingers_drag\">、一起看、versionName、uses-permission、application-label",
        ]
    )


def _find_matching_string_resources(
    resources: list[StringResource],
    query: str,
) -> list[StringResource]:
    normalized = query.casefold()
    matches: list[StringResource] = []
    for resource in resources:
        if normalized in resource.name.casefold():
            matches.append(resource)
            continue
        if any(normalized in value.casefold() for value in resource.values.values()):
            matches.append(resource)
    return matches


def _render_string_resource_report(
    header: list[str],
    resources: list[StringResource],
    references: dict[str, list[XmlReference]],
    include_match_summary: bool,
    total_matches: int | None = None,
) -> str:
    lines = list(header)
    if include_match_summary:
        total = total_matches if total_matches is not None else len(resources)
        lines.append(f"匹配到 {total} 个字符串资源")
    for index, resource in enumerate(resources, start=1):
        if include_match_summary:
            lines.append(f"[{index}] string/{resource.name}")
        else:
            lines.append(f"资源名称：string/{resource.name}")
        lines.append(f"资源 ID：{resource.resource_id}")
        lines.append(f"默认值：{resource.value_for('default') or '<未定义>'}")
        lines.append(f"zh-rCN：{resource.value_for('zh-rCN') or '<未定义>'}")
        lines.append(
            f"XML：<string name=\"{resource.name}\">"
            f"{resource.value_for('zh-rCN') or resource.value_for('default') or ''}"
            "</string>"
        )
        resource_references = references.get(resource.resource_id, [])
        if resource_references:
            lines.append("常见 XML 引用位置：")
            for reference in resource_references:
                location = reference.file_path
                if reference.line_number:
                    location = f"{location}:{reference.line_number}"
                detail = reference.attribute_name or reference.raw_line
                if reference.element_name:
                    lines.append(f"- {location} [{reference.element_name}] -> {detail}")
                else:
                    lines.append(f"- {location} -> {detail}")
        else:
            lines.append(
                "常见 XML 引用位置：<未在 AndroidManifest.xml、res/layout、res/menu、res/xml、res/navigation 中找到，可能通过代码引用>"
            )
        if include_match_summary and index < len(resources):
            lines.append("")
    if include_match_summary and total_matches is not None and total_matches > len(resources):
        lines.append(f"其余 {total_matches - len(resources)} 个匹配结果未展开。")
    return "\n".join(lines)


def _find_resource_references(
    aapt2_path: Path,
    apk_path: Path,
    resource_ids: list[str],
    limit_per_resource: int = 10,
) -> dict[str, list[XmlReference]]:
    target_ids = {resource_id.lower(): resource_id for resource_id in resource_ids}
    references: dict[str, list[XmlReference]] = {
        resource_id: [] for resource_id in resource_ids
    }
    candidate_files = _candidate_xml_files(apk_path)

    for xml_file in candidate_files:
        output = _run_aapt2_dump(
            aapt2_path,
            "xmltree",
            apk_path,
            extra_args=["--file", xml_file],
        )
        lines = output.splitlines()
        for index, line in enumerate(lines):
            attribute_match = XML_ATTRIBUTE.match(line)
            if not attribute_match:
                continue
            resource_id = attribute_match.group("resource_id").lower()
            if resource_id not in target_ids:
                continue
            original_resource_id = target_ids[resource_id]
            if len(references[original_resource_id]) >= limit_per_resource:
                continue
            element_name, line_number = _nearest_element(lines, index)
            references[original_resource_id].append(
                XmlReference(
                    file_path=xml_file,
                    element_name=element_name,
                    line_number=line_number,
                    attribute_name=_simplify_attribute_line(line.strip()),
                    raw_line=line.strip(),
                )
            )
    return references


def _candidate_xml_files(apk_path: Path) -> list[str]:
    with zipfile.ZipFile(apk_path) as apk:
        return [
            name
            for name in apk.namelist()
            if name.endswith(".xml")
            and (
                name == "AndroidManifest.xml"
                or name.startswith("res/layout")
                or name.startswith("res/menu")
                or name.startswith("res/xml")
                or name.startswith("res/navigation")
            )
        ]


def _nearest_element(lines: list[str], index: int) -> tuple[str, str]:
    for offset in range(index, -1, -1):
        match = XML_ELEMENT.match(lines[offset])
        if match:
            return match.group("name") or "", match.group("line") or ""
    return "", ""


def _simplify_attribute_line(line: str) -> str:
    if "android.com/apk/res/android:" in line:
        line = line.replace("http://schemas.android.com/apk/res/android:", "android:")
    line = line.replace("A: ", "")
    line = re.sub(r"\([^)]+\)", "", line)
    line = re.sub(r"\s+", " ", line).strip()
    return line


def _run_aapt2_dump(
    aapt2_path: Path,
    dump_target: str,
    apk_path: Path,
    extra_args: list[str] | None = None,
) -> str:
    command = [str(aapt2_path), "dump", dump_target]
    if extra_args:
        command.extend(extra_args)
    command.append(str(apk_path))
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    if result.returncode != 0:
        stderr = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(f"aapt2 dump {dump_target} 失败：{stderr}")
    return result.stdout


def _find_matches(output: str, query: str, limit: int = 20) -> list[str]:
    normalized = query.casefold()
    matches: list[str] = []
    for line in output.splitlines():
        candidate = line.strip()
        if not candidate:
            continue
        if normalized not in candidate.casefold():
            continue
        matches.append(candidate)
        if len(matches) >= limit:
            break
    return matches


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
