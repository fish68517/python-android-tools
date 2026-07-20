from __future__ import annotations

from abc import ABC
from pathlib import Path
from typing import Any


class Adapter(ABC):
    def __init__(
        self,
        name: str,
        config: dict[str, Any],
        *,
        run_dir: Path,
        dry_run: bool = False,
    ) -> None:
        self.name = name
        self.config = config
        self.run_dir = run_dir
        self.dry_run = dry_run

    def open(self) -> None:
        pass

    def close(self) -> None:
        pass

    def execute(self, params: dict[str, Any]) -> str:
        raise NotImplementedError(f"Adapter '{self.name}' does not support execute")

    def send(self, params: dict[str, Any]) -> str:
        raise NotImplementedError(f"Adapter '{self.name}' does not support send")

    def query(self, params: dict[str, Any]) -> str:
        raise NotImplementedError(f"Adapter '{self.name}' does not support query")

    def doctor(self) -> list[dict[str, str]]:
        return []
