from __future__ import annotations

import copy
import os
import random
import re
from typing import Any

import yaml

from scenario_runner.errors import ScenarioValidationError


TOKEN_PATTERN = re.compile(r"\$\{([A-Za-z0-9_.-]+)\}")


class VariableResolver:
    def __init__(
        self,
        variables: dict[str, Any],
        *,
        profile: dict[str, Any] | None = None,
        runtime: dict[str, Any] | None = None,
        overrides: list[str] | None = None,
    ) -> None:
        raw_variables = copy.deepcopy(variables)
        for override in overrides or []:
            key, value = parse_override(override)
            set_dotted_value(raw_variables, key, value)

        seed = raw_variables.get("random_seed")
        self._random = random.Random(seed)
        self.profile = copy.deepcopy(profile or {})
        self.runtime = copy.deepcopy(runtime or {})
        self.variables = self._materialize_random(raw_variables)
        self.variables = self._resolve_variable_dependencies(self.variables)

    def resolve(self, value: Any) -> Any:
        if isinstance(value, dict):
            return {key: self.resolve(item) for key, item in value.items()}
        if isinstance(value, list):
            return [self.resolve(item) for item in value]
        if not isinstance(value, str):
            return value

        exact_match = TOKEN_PATTERN.fullmatch(value)
        if exact_match:
            return copy.deepcopy(self._lookup(exact_match.group(1)))

        def replace(match: re.Match[str]) -> str:
            return str(self._lookup(match.group(1)))

        resolved = TOKEN_PATTERN.sub(replace, value)
        if "${" in resolved:
            raise ScenarioValidationError(f"Unresolved variable expression: {resolved}")
        return resolved

    def _lookup(self, path: str) -> Any:
        if path.startswith("variables."):
            return get_dotted_value(self.variables, path[len("variables.") :])
        if path.startswith("profile."):
            return get_dotted_value(self.profile, path[len("profile.") :])
        if path.startswith("runtime."):
            return get_dotted_value(self.runtime, path[len("runtime.") :])
        if path.startswith("env."):
            env_name = path[len("env.") :]
            if env_name not in os.environ:
                raise ScenarioValidationError(
                    f"Environment variable '{env_name}' is not defined"
                )
            return os.environ[env_name]
        raise ScenarioValidationError(f"Unsupported variable namespace: {path}")

    def _materialize_random(self, value: Any) -> Any:
        if isinstance(value, dict):
            if set(value) == {"random"} and isinstance(value["random"], dict):
                bounds = value["random"]
                if "min" not in bounds or "max" not in bounds:
                    raise ScenarioValidationError(
                        "Random variable requires both 'min' and 'max'"
                    )
                minimum = bounds["min"]
                maximum = bounds["max"]
                if isinstance(minimum, int) and isinstance(maximum, int):
                    return self._random.randint(minimum, maximum)
                return self._random.uniform(float(minimum), float(maximum))
            return {
                key: self._materialize_random(item) for key, item in value.items()
            }
        if isinstance(value, list):
            return [self._materialize_random(item) for item in value]
        return value

    def _resolve_variable_dependencies(self, variables: dict[str, Any]) -> dict[str, Any]:
        current = copy.deepcopy(variables)
        self.variables = current
        for _ in range(20):
            before = repr(current)
            self.variables = current
            try:
                current = self.resolve(current)
            except ScenarioValidationError as error:
                if "Unresolved variable" not in str(error):
                    raise
            if repr(current) == before:
                break
        self.variables = current
        unresolved = _find_unresolved(current)
        if unresolved:
            raise ScenarioValidationError(
                f"Variable dependency could not be resolved: {unresolved[0]}"
            )
        return current


def parse_override(text: str) -> tuple[str, Any]:
    if "=" not in text:
        raise ScenarioValidationError(
            f"Invalid --set value '{text}', expected key=value"
        )
    key, raw_value = text.split("=", 1)
    key = key.strip()
    if not key:
        raise ScenarioValidationError("Override key cannot be empty")
    try:
        value = yaml.safe_load(raw_value)
    except yaml.YAMLError as error:
        raise ScenarioValidationError(f"Invalid override '{text}': {error}") from error
    return key, value


def get_dotted_value(mapping: dict[str, Any], path: str) -> Any:
    current: Any = mapping
    for part in path.split("."):
        if not isinstance(current, dict) or part not in current:
            raise ScenarioValidationError(f"Unknown variable path: {path}")
        current = current[part]
    return current


def set_dotted_value(mapping: dict[str, Any], path: str, value: Any) -> None:
    current = mapping
    parts = path.split(".")
    for part in parts[:-1]:
        child = current.get(part)
        if child is None:
            child = {}
            current[part] = child
        if not isinstance(child, dict):
            raise ScenarioValidationError(
                f"Cannot set '{path}': '{part}' is not a mapping"
            )
        current = child
    current[parts[-1]] = value


def _find_unresolved(value: Any) -> list[str]:
    if isinstance(value, dict):
        result: list[str] = []
        for item in value.values():
            result.extend(_find_unresolved(item))
        return result
    if isinstance(value, list):
        result = []
        for item in value:
            result.extend(_find_unresolved(item))
        return result
    if isinstance(value, str) and "${" in value:
        return [value]
    return []
