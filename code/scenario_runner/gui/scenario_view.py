from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from scenario_runner.scenario import apply_profile, load_scenario


@dataclass(frozen=True)
class ScenarioSummary:
    path: Path
    relative_path: str
    name: str
    description: str
    profiles: tuple[str, ...]


def scan_scenarios(root: Path) -> tuple[list[ScenarioSummary], list[str]]:
    summaries: list[ScenarioSummary] = []
    errors: list[str] = []
    if not root.is_dir():
        return [], [f"场景目录不存在：{root}"]
    paths = sorted({*root.rglob("*.yaml"), *root.rglob("*.yml")})
    for path in paths:
        try:
            scenario = load_scenario(path)
            profiles = tuple(scenario.get("profiles", {}).keys()) or ("default",)
            summaries.append(
                ScenarioSummary(
                    path=path.resolve(),
                    relative_path=str(path.relative_to(root)),
                    name=str(scenario["name"]),
                    description=str(scenario.get("description", "")),
                    profiles=profiles,
                )
            )
        except Exception as error:
            errors.append(f"{path.name}: {error}")
    return summaries, errors


def load_profile_view(path: Path, profile: str) -> dict[str, Any]:
    scenario = load_scenario(path)
    return apply_profile(scenario, profile)


def flatten_variables(variables: dict[str, Any]) -> list[tuple[str, str]]:
    flattened: list[tuple[str, str]] = []

    def visit(value: Any, prefix: str) -> None:
        if isinstance(value, dict) and not _is_random_value(value):
            for key, child in value.items():
                child_path = f"{prefix}.{key}" if prefix else str(key)
                visit(child, child_path)
            return
        flattened.append((prefix, _to_yaml_scalar(value)))

    for key, value in variables.items():
        visit(value, str(key))
    return flattened


def _is_random_value(value: dict[str, Any]) -> bool:
    return set(value) == {"random"} and isinstance(value.get("random"), dict)


def _to_yaml_scalar(value: Any) -> str:
    if isinstance(value, str):
        return value
    if value is None:
        return "null"
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, (int, float)):
        return str(value)
    return yaml.safe_dump(
        value,
        allow_unicode=True,
        default_flow_style=True,
        sort_keys=False,
    ).strip()
