from __future__ import annotations

import subprocess
import threading
from collections import deque
from pathlib import Path
from typing import Any

from scenario_runner.adapters.adb import AdbAdapter, format_command
from scenario_runner.errors import AdapterError


class LogcatAdapter(AdbAdapter):
    def __init__(
        self,
        name: str,
        config: dict[str, Any],
        *,
        run_dir: Path,
        dry_run: bool = False,
    ) -> None:
        super().__init__(name, config, run_dir=run_dir, dry_run=dry_run)
        self.output_path = run_dir / str(config.get("output", "device.logcat"))
        self._lines: deque[str] = deque(maxlen=int(config.get("max_lines", 200000)))
        self._lock = threading.Lock()
        self._process: subprocess.Popen[str] | None = None
        self._thread: threading.Thread | None = None
        self._stream = None

    def open(self) -> None:
        self.output_path.parent.mkdir(parents=True, exist_ok=True)
        if self.dry_run:
            self._append_line("DRY-RUN: logcat capture not started\n")
            self.output_path.write_text(self.text(), encoding="utf-8")
            return
        if self.config.get("clear", False):
            self.run_adb(["logcat", "-c"])
        args = self.adb_prefix() + ["logcat", "-v", str(self.config.get("format", "threadtime"))]
        filters = self.config.get("filters", [])
        if isinstance(filters, str):
            filters = [filters]
        args.extend(str(item) for item in filters)
        try:
            self._stream = self.output_path.open("w", encoding="utf-8", newline="")
            self._process = subprocess.Popen(
                args,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                shell=False,
            )
        except (OSError, subprocess.SubprocessError) as error:
            if self._stream:
                self._stream.close()
            raise AdapterError(
                f"Cannot start logcat adapter '{self.name}': {error}; "
                f"command={format_command(args)}"
            ) from error
        self._thread = threading.Thread(
            target=self._read_loop,
            name=f"logcat-{self.name}",
            daemon=True,
        )
        self._thread.start()

    def close(self) -> None:
        process = self._process
        if process and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)
        if self._thread:
            self._thread.join(timeout=3)
        if self._stream:
            self._stream.flush()
            self._stream.close()
        self._process = None
        self._thread = None
        self._stream = None

    def query(self, params: dict[str, Any]) -> str:
        return self.text()

    def text(self) -> str:
        with self._lock:
            return "".join(self._lines)

    def lines(self) -> list[str]:
        with self._lock:
            return list(self._lines)

    def _read_loop(self) -> None:
        process = self._process
        if process is None or process.stdout is None:
            return
        for line in process.stdout:
            self._append_line(line)

    def _append_line(self, line: str) -> None:
        with self._lock:
            self._lines.append(line)
        if self._stream:
            self._stream.write(line)
            self._stream.flush()
