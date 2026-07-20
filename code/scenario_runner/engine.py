from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from scenario_runner.adapters import AdapterManager
from scenario_runner.errors import AssertionFailure, ScenarioRunnerError, StepExecutionError
from scenario_runner.models import RunResult, StepResult
from scenario_runner.reporting import write_reports
from scenario_runner.variables import VariableResolver


@dataclass
class ActionOutcome:
    output: str = ""
    evidence: list[str] = field(default_factory=list)
    status: str = "PASS"


class ScenarioEngine:
    def __init__(
        self,
        scenario: dict[str, Any],
        *,
        reports_root: str | Path,
        overrides: list[str] | None = None,
        dry_run: bool = False,
        echo: bool = True,
    ) -> None:
        self.scenario = scenario
        self.dry_run = dry_run
        self.echo = echo
        self._step_counter = 0
        self._run_started_perf = 0.0

        now = datetime.now()
        safe_name = _safe_filename(str(scenario["name"]))
        run_id = f"{now:%Y%m%d_%H%M%S_%f}_{safe_name}"
        self.run_dir = Path(reports_root).resolve() / run_id
        self.run_dir.mkdir(parents=True, exist_ok=False)
        self.log_path = self.run_dir / "runner.log"
        runtime = {"run_id": run_id, "report_dir": str(self.run_dir)}
        self.resolver = VariableResolver(
            scenario.get("variables", {}),
            profile=scenario.get("_profile", {}),
            runtime=runtime,
            overrides=overrides,
        )
        adapter_configs = self.resolver.resolve(scenario.get("adapters", {}))
        self.adapters = AdapterManager(
            adapter_configs,
            run_dir=self.run_dir,
            dry_run=dry_run,
        )
        self.result = RunResult(
            run_id=run_id,
            scenario_name=str(scenario["name"]),
            scenario_path=str(scenario.get("_scenario_path", "")),
            profile=str(scenario.get("_profile_name", "default")),
            status="RUNNING",
            started_at=_iso_now(),
            variables=self.resolver.variables,
            report_dir=str(self.run_dir),
        )

    def run(self) -> RunResult:
        self._run_started_perf = time.perf_counter()
        primary_error: Exception | None = None
        self._log(
            f"RUN START id={self.result.run_id} scenario={self.result.scenario_name} "
            f"profile={self.result.profile} dry_run={self.dry_run}"
        )
        try:
            self.adapters.open_all()
            self._execute_steps(self.scenario.get("setup", []), "setup")
            self._execute_steps(self.scenario.get("steps", []), "steps")
            self._execute_steps(self.scenario.get("assertions", []), "assertions")
        except Exception as error:
            primary_error = error
            self.result.status = "FAIL"
            self.result.error = str(error)
            self._log(f"RUN ERROR {type(error).__name__}: {error}")
        finally:
            try:
                self._execute_steps(self.scenario.get("teardown", []), "teardown")
            except Exception as error:
                self._log(f"TEARDOWN ERROR {type(error).__name__}: {error}")
                if primary_error is None:
                    primary_error = error
                    self.result.status = "FAIL"
                    self.result.error = f"Teardown failed: {error}"
            try:
                self.adapters.close_all()
            except Exception as error:
                self._log(f"ADAPTER CLOSE ERROR {type(error).__name__}: {error}")
                if primary_error is None:
                    primary_error = error
                    self.result.status = "FAIL"
                    self.result.error = f"Adapter cleanup failed: {error}"

        if primary_error is None:
            self.result.status = "PASS"
        self.result.ended_at = _iso_now()
        self.result.duration_ms = int((time.perf_counter() - self._run_started_perf) * 1000)
        self._log(
            f"RUN END status={self.result.status} duration_ms={self.result.duration_ms} "
            f"report_dir={self.run_dir}"
        )
        for standard_artifact in ("runner.log", "device.logcat"):
            if (self.run_dir / standard_artifact).is_file() and standard_artifact not in self.result.artifacts:
                self.result.artifacts.append(standard_artifact)
        write_reports(self.result, self.run_dir)
        return self.result

    def _execute_steps(self, steps: list[dict[str, Any]], section: str) -> None:
        for index, raw_step in enumerate(steps):
            self._execute_step(raw_step, f"{section}[{index}]")

    def _execute_step(self, raw_step: dict[str, Any], location: str) -> None:
        self._step_counter += 1
        step_id = f"S{self._step_counter:04d}"
        step = self.resolver.resolve(raw_step)
        action = str(step["action"])
        name = str(step.get("name", location))
        adapter_name = step.get("adapter")
        started_at = _iso_now()
        started_perf = time.perf_counter()
        self._log(
            f"STEP START id={step_id} action={action} name={name} adapter={adapter_name or '-'}"
        )
        result = StepResult(
            step_id=step_id,
            name=name,
            action=action,
            status="RUNNING",
            started_at=started_at,
            ended_at="",
            duration_ms=0,
            adapter=str(adapter_name) if adapter_name else None,
            request=_reportable_request(step),
        )
        self.result.steps.append(result)
        try:
            outcome = self._perform_action(step, location)
            result.status = outcome.status
            result.output = outcome.output
            result.evidence = outcome.evidence
        except Exception as error:
            result.status = "FAIL"
            result.error = str(error)
            raise
        finally:
            result.ended_at = _iso_now()
            result.duration_ms = int((time.perf_counter() - started_perf) * 1000)
            self._log(
                f"STEP END id={step_id} status={result.status} duration_ms={result.duration_ms}"
            )

    def _perform_action(self, step: dict[str, Any], location: str) -> ActionOutcome:
        action = str(step["action"])
        if action == "wait":
            milliseconds = float(step["ms"])
            if milliseconds < 0:
                raise StepExecutionError("wait.ms cannot be negative")
            if not self.dry_run:
                time.sleep(milliseconds / 1000.0)
            return ActionOutcome(output=f"waited {milliseconds:g} ms")

        if action == "repeat":
            count = int(step["count"])
            if count < 0:
                raise StepExecutionError("repeat.count cannot be negative")
            for repeat_index in range(count):
                self._log(f"REPEAT location={location} iteration={repeat_index + 1}/{count}")
                for child_index, child in enumerate(step["steps"]):
                    self._execute_step(
                        child,
                        f"{location}.repeat[{repeat_index + 1}].steps[{child_index}]",
                    )
            return ActionOutcome(output=f"completed {count} iteration(s)")

        if action == "adb":
            adapter = self.adapters.get(step.get("adapter"), action=action)
            return ActionOutcome(output=adapter.execute(step))

        if action == "send":
            adapter = self.adapters.get(step.get("adapter"), action=action)
            params = _action_params(step)
            return ActionOutcome(output=adapter.send(params))

        if action == "query":
            adapter = self.adapters.get(step.get("adapter"), action=action)
            params = _action_params(step)
            return ActionOutcome(output=adapter.query(params))

        if action == "assert_log":
            return self._assert_log(step)

        if action == "assert_order":
            return self._assert_order(step)

        if action == "collect_artifacts":
            return self._collect_artifacts(step)

        raise StepExecutionError(f"Unsupported action at runtime: {action}")

    def _assert_log(self, step: dict[str, Any]) -> ActionOutcome:
        if self.dry_run:
            return ActionOutcome(
                output="DRY-RUN: log assertion skipped",
                status="SKIPPED",
            )
        logcat = self.adapters.logcat(step.get("adapter"), action="assert_log")
        params = _action_params(step)
        timeout_ms = int(params.get("timeout_ms", 0))
        poll_ms = max(10, int(params.get("poll_ms", 100)))
        deadline = time.monotonic() + timeout_ms / 1000.0
        last_failures: list[str] = []
        while True:
            text = logcat.text()
            last_failures = _evaluate_log_assertion(text, params)
            if not last_failures:
                evidence = _matching_lines(logcat.lines(), params)
                return ActionOutcome(
                    output="log assertion passed",
                    evidence=evidence,
                )
            if time.monotonic() >= deadline:
                break
            time.sleep(poll_ms / 1000.0)
        raise AssertionFailure("; ".join(last_failures))

    def _assert_order(self, step: dict[str, Any]) -> ActionOutcome:
        if self.dry_run:
            return ActionOutcome(
                output="DRY-RUN: order assertion skipped",
                status="SKIPPED",
            )
        logcat = self.adapters.logcat(step.get("adapter"), action="assert_order")
        params = _action_params(step)
        sequence = params.get("order", params.get("contains"))
        if not isinstance(sequence, list) or len(sequence) < 2:
            raise StepExecutionError("assert_order requires at least two entries in 'order'")
        timeout_ms = int(params.get("timeout_ms", 0))
        poll_ms = max(10, int(params.get("poll_ms", 100)))
        deadline = time.monotonic() + timeout_ms / 1000.0
        failure = ""
        while True:
            failure = _order_failure(logcat.text(), [str(item) for item in sequence])
            if not failure:
                evidence = _matching_lines(logcat.lines(), {"contains": sequence})
                return ActionOutcome(
                    output="log order assertion passed",
                    evidence=evidence,
                )
            if time.monotonic() >= deadline:
                break
            time.sleep(poll_ms / 1000.0)
        raise AssertionFailure(failure)

    def _collect_artifacts(self, step: dict[str, Any]) -> ActionOutcome:
        params = _action_params(step)
        artifact_specs = params.get("artifacts") or [
            {
                "name": "dumpsys_activity.txt",
                "command": ["shell", "dumpsys", "activity", "activities"],
            },
            {
                "name": "dumpsys_window.txt",
                "command": ["shell", "dumpsys", "window", "windows"],
            },
            {
                "name": "dumpsys_display.txt",
                "command": ["shell", "dumpsys", "display"],
            },
        ]
        if not isinstance(artifact_specs, list):
            raise StepExecutionError("collect_artifacts.artifacts must be a list")
        adapter = self.adapters.get(step.get("adapter"), action="adb")
        artifact_dir = self.run_dir / "artifacts"
        artifact_dir.mkdir(parents=True, exist_ok=True)
        collected: list[str] = []
        for index, spec in enumerate(artifact_specs):
            if not isinstance(spec, dict) or "command" not in spec:
                raise StepExecutionError(
                    f"Artifact entry {index} requires 'name' and 'command'"
                )
            name = _safe_artifact_name(str(spec.get("name", f"artifact_{index}.txt")))
            output = adapter.execute(
                {
                    "command": spec["command"],
                    "timeout_seconds": spec.get("timeout_seconds", 30),
                }
            )
            artifact_path = artifact_dir / name
            artifact_path.write_text(output, encoding="utf-8")
            relative_path = str(artifact_path.relative_to(self.run_dir))
            self.result.artifacts.append(relative_path)
            collected.append(relative_path)
        return ActionOutcome(output="\n".join(collected))

    def _log(self, message: str) -> None:
        line = f"{_iso_now()} {message}"
        with self.log_path.open("a", encoding="utf-8") as stream:
            stream.write(line + "\n")
        if self.echo:
            print(line, flush=True)


def _action_params(step: dict[str, Any]) -> dict[str, Any]:
    params = step.get("params", {})
    if not isinstance(params, dict):
        raise StepExecutionError("step.params must be a mapping")
    merged = dict(params)
    reserved = {"name", "action", "adapter", "params", "continue_on_failure"}
    for key, value in step.items():
        if key not in reserved:
            merged.setdefault(key, value)
    return merged


def _evaluate_log_assertion(text: str, params: dict[str, Any]) -> list[str]:
    failures: list[str] = []
    contains = _string_list(params.get("contains"))
    not_contains = _string_list(params.get("not_contains"))
    regexes = _string_list(params.get("regex"))
    if not contains and not not_contains and not regexes and "count" not in params:
        return ["assert_log requires contains, not_contains, regex, or count"]
    for expected in contains:
        if expected not in text:
            failures.append(f"missing log text: {expected!r}")
    for forbidden in not_contains:
        if forbidden in text:
            failures.append(f"forbidden log text found: {forbidden!r}")
    for pattern in regexes:
        try:
            matched = re.search(pattern, text, flags=re.MULTILINE)
        except re.error as error:
            failures.append(f"invalid regex {pattern!r}: {error}")
            continue
        if not matched:
            failures.append(f"regex did not match: {pattern!r}")
    if "count" in params:
        count_config = params["count"]
        if not isinstance(count_config, dict):
            failures.append("count must be a mapping with text and equals/min/max")
        else:
            needle = str(count_config.get("text", ""))
            if not needle:
                failures.append("count.text cannot be empty")
            else:
                actual = text.count(needle)
                if "equals" in count_config and actual != int(count_config["equals"]):
                    failures.append(
                        f"count for {needle!r} expected {count_config['equals']}, actual {actual}"
                    )
                if "min" in count_config and actual < int(count_config["min"]):
                    failures.append(
                        f"count for {needle!r} expected >= {count_config['min']}, actual {actual}"
                    )
                if "max" in count_config and actual > int(count_config["max"]):
                    failures.append(
                        f"count for {needle!r} expected <= {count_config['max']}, actual {actual}"
                    )
    return failures


def _order_failure(text: str, sequence: list[str]) -> str:
    cursor = 0
    for item in sequence:
        position = text.find(item, cursor)
        if position < 0:
            return f"log order mismatch: {item!r} was not found after offset {cursor}"
        cursor = position + len(item)
    return ""


def _matching_lines(lines: list[str], params: dict[str, Any]) -> list[str]:
    needles = _string_list(params.get("contains")) + _string_list(
        params.get("not_contains")
    )
    if "order" in params:
        needles.extend(_string_list(params["order"]))
    evidence: list[str] = []
    for line in lines:
        if any(needle in line for needle in needles):
            evidence.append(line.rstrip())
        if len(evidence) >= int(params.get("evidence_lines", 50)):
            break
    return evidence


def _string_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item) for item in value]
    return [str(value)]


def _reportable_request(step: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in step.items() if key != "steps"}


def _safe_filename(value: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", value).strip("_.")
    return safe[:80] or "scenario"


def _safe_artifact_name(value: str) -> str:
    name = Path(value).name
    return _safe_filename(name.rsplit(".", 1)[0]) + (Path(name).suffix or ".txt")


def _iso_now() -> str:
    return datetime.now().astimezone().isoformat(timespec="milliseconds")
