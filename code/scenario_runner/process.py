from __future__ import annotations

import subprocess
import time
from collections.abc import Sequence

from scenario_runner.models import CommandResult


def run_process(
    command: Sequence[str],
    *,
    timeout_seconds: float = 30,
    cwd: str | None = None,
) -> CommandResult:
    started = time.perf_counter()
    try:
        completed = subprocess.run(
            list(command),
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_seconds,
            check=False,
            shell=False,
        )
        return CommandResult(
            command=list(command),
            return_code=completed.returncode,
            stdout=completed.stdout,
            stderr=completed.stderr,
            duration_ms=int((time.perf_counter() - started) * 1000),
        )
    except FileNotFoundError as error:
        return CommandResult(
            command=list(command),
            return_code=127,
            stderr=str(error),
            duration_ms=int((time.perf_counter() - started) * 1000),
        )
    except subprocess.TimeoutExpired as error:
        stdout = _decode_timeout_stream(error.stdout)
        stderr = _decode_timeout_stream(error.stderr)
        return CommandResult(
            command=list(command),
            return_code=124,
            stdout=stdout,
            stderr=f"{stderr}\nCommand timed out after {timeout_seconds}s".strip(),
            duration_ms=int((time.perf_counter() - started) * 1000),
        )


def _decode_timeout_stream(value: str | bytes | None) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value
