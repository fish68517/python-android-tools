from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class CommandResult:
    command: list[str]
    return_code: int
    stdout: str = ""
    stderr: str = ""
    duration_ms: int = 0

    @property
    def succeeded(self) -> bool:
        return self.return_code == 0


@dataclass
class StepResult:
    step_id: str
    name: str
    action: str
    status: str
    started_at: str
    ended_at: str
    duration_ms: int
    adapter: str | None = None
    request: dict[str, Any] = field(default_factory=dict)
    output: str = ""
    error: str = ""
    evidence: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RunResult:
    run_id: str
    scenario_name: str
    scenario_path: str
    profile: str
    status: str
    started_at: str
    ended_at: str = ""
    duration_ms: int = 0
    variables: dict[str, Any] = field(default_factory=dict)
    steps: list[StepResult] = field(default_factory=list)
    artifacts: list[str] = field(default_factory=list)
    error: str = ""
    report_dir: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            **asdict(self),
            "steps": [step.to_dict() for step in self.steps],
        }
