from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import yaml

from scenario_runner.errors import ScenarioValidationError


SUPPORTED_ACTIONS = {
    "adb",
    "send",
    "query",
    "wait",
    "repeat",
    "assert_log",
    "assert_order",
    "collect_artifacts",
}

SUPPORTED_ADAPTER_TYPES = {
    "adb_shell",
    "adb_logcat",
    "android_broadcast",
    "android_content",
}


def load_scenario(path: str | Path) -> dict[str, Any]:
    scenario_path = Path(path).resolve()
    if not scenario_path.is_file():
        raise ScenarioValidationError(f"Scenario file does not exist: {scenario_path}")
    try:
        with scenario_path.open("r", encoding="utf-8-sig") as stream:
            data = yaml.safe_load(stream)
    except yaml.YAMLError as error:
        raise ScenarioValidationError(f"Invalid YAML in {scenario_path}: {error}") from error
    except OSError as error:
        raise ScenarioValidationError(f"Cannot read scenario {scenario_path}: {error}") from error

    validate_scenario(data, scenario_path)
    data["_scenario_path"] = str(scenario_path)
    return data


def validate_scenario(data: Any, path: Path | None = None) -> None:
    label = str(path) if path else "scenario"
    if not isinstance(data, dict):
        raise ScenarioValidationError(f"{label}: top-level YAML value must be a mapping")
    if data.get("version", 1) != 1:
        raise ScenarioValidationError(f"{label}: only DSL version 1 is supported")
    if not isinstance(data.get("name"), str) or not data["name"].strip():
        raise ScenarioValidationError(f"{label}: 'name' must be a non-empty string")

    for mapping_name in ("variables", "profiles", "adapters"):
        value = data.get(mapping_name, {})
        if not isinstance(value, dict):
            raise ScenarioValidationError(f"{label}: '{mapping_name}' must be a mapping")

    adapters = data.get("adapters", {})
    for adapter_name, config in adapters.items():
        if not isinstance(config, dict):
            raise ScenarioValidationError(
                f"{label}: adapter '{adapter_name}' must be a mapping"
            )
        adapter_type = config.get("type")
        if adapter_type not in SUPPORTED_ADAPTER_TYPES:
            supported = ", ".join(sorted(SUPPORTED_ADAPTER_TYPES))
            raise ScenarioValidationError(
                f"{label}: adapter '{adapter_name}' has unsupported type "
                f"'{adapter_type}', expected one of: {supported}"
            )

    for section in ("setup", "steps", "assertions", "teardown"):
        steps = data.get(section, [])
        if not isinstance(steps, list):
            raise ScenarioValidationError(f"{label}: '{section}' must be a list")
        _validate_steps(steps, f"{label}.{section}", adapters)


def apply_profile(scenario: dict[str, Any], profile_name: str) -> dict[str, Any]:
    resolved = copy.deepcopy(scenario)
    profiles = resolved.get("profiles", {})
    if not profiles and profile_name == "default":
        profiles = {"default": {}}
    if profile_name not in profiles:
        available = ", ".join(sorted(profiles)) or "<none>"
        raise ScenarioValidationError(
            f"Profile '{profile_name}' does not exist; available profiles: {available}"
        )
    profile = copy.deepcopy(profiles[profile_name] or {})
    if not isinstance(profile, dict):
        raise ScenarioValidationError(f"Profile '{profile_name}' must be a mapping")

    overrides = profile.pop("overrides", {})
    if overrides:
        if not isinstance(overrides, dict):
            raise ScenarioValidationError(
                f"Profile '{profile_name}'.overrides must be a mapping"
            )
        resolved = deep_merge(resolved, overrides)

    adb_path = profile.get("adb_path", profile.get("adb"))
    serial = profile.get("serial", profile.get("device"))
    if serial == "auto":
        serial = None
    for adapter_config in resolved.get("adapters", {}).values():
        if adb_path and "adb_path" not in adapter_config:
            adapter_config["adb_path"] = adb_path
        if serial and "serial" not in adapter_config:
            adapter_config["serial"] = serial

    resolved["_profile"] = profile
    resolved["_profile_name"] = profile_name
    validate_scenario(resolved, Path(resolved.get("_scenario_path", "scenario")))
    return resolved


def deep_merge(base: dict[str, Any], overlay: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(base)
    for key, value in overlay.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def _validate_steps(
    steps: list[Any], section: str, adapters: dict[str, Any]
) -> None:
    for index, step in enumerate(steps):
        location = f"{section}[{index}]"
        if not isinstance(step, dict):
            raise ScenarioValidationError(f"{location}: step must be a mapping")
        action = step.get("action")
        if action not in SUPPORTED_ACTIONS:
            supported = ", ".join(sorted(SUPPORTED_ACTIONS))
            raise ScenarioValidationError(
                f"{location}: unsupported action '{action}', expected one of: {supported}"
            )
        adapter = step.get("adapter")
        if adapter is not None and adapter not in adapters:
            raise ScenarioValidationError(
                f"{location}: references undefined adapter '{adapter}'"
            )
        if action == "repeat":
            count = step.get("count")
            if count is None:
                raise ScenarioValidationError(f"{location}: repeat requires 'count'")
            child_steps = step.get("steps")
            if not isinstance(child_steps, list) or not child_steps:
                raise ScenarioValidationError(
                    f"{location}: repeat requires a non-empty 'steps' list"
                )
            _validate_steps(child_steps, f"{location}.steps", adapters)
        elif action == "wait" and "ms" not in step:
            raise ScenarioValidationError(f"{location}: wait requires 'ms'")
