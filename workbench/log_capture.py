from __future__ import annotations

import re
import shutil
import tempfile
from datetime import datetime
from pathlib import Path
from typing import TextIO


INVALID_FILENAME_CHARS = re.compile(r"[^A-Za-z0-9._-]+")


class LogCaptureSession:
    """Persist one filtered logcat session without retaining it in memory."""

    def __init__(self) -> None:
        self.path: Path | None = None
        self._stream: TextIO | None = None
        self.line_count = 0

    def start(self, command: list[str], serial: str, filters: list[str]) -> None:
        self.close(delete=True)
        stream = tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            prefix="sgm_display_mirror_logcat_",
            suffix=".log",
            delete=False,
            buffering=1,
        )
        self._stream = stream
        self.path = Path(stream.name)
        self.line_count = 0
        started_at = datetime.now().astimezone().isoformat(timespec="seconds")
        stream.write(f"# startedAt: {started_at}\n")
        stream.write(f"# serial: {serial or '<default>'}\n")
        stream.write(f"# command: {' '.join(command)}\n")
        stream.write(f"# filters: {', '.join(filters) if filters else '<none>'}\n\n")

    def append(self, line: str) -> None:
        if self._stream is None:
            return
        self._stream.write(f"{line}\n")
        self.line_count += 1

    def export_to(self, destination: Path) -> int:
        if self.path is None or self._stream is None:
            raise RuntimeError("当前没有可导出的 logcat 采集会话")
        self._stream.flush()
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(self.path, destination)
        return destination.stat().st_size

    def has_log_lines(self) -> bool:
        return self.line_count > 0

    def close(self, delete: bool = False) -> None:
        if self._stream is not None:
            self._stream.close()
            self._stream = None
        if delete and self.path is not None:
            self.path.unlink(missing_ok=True)
            self.path = None
        self.line_count = 0


def default_log_filename(serial: str, now: datetime | None = None) -> str:
    timestamp = (now or datetime.now()).strftime("%Y%m%d_%H%M%S")
    safe_serial = INVALID_FILENAME_CHARS.sub("_", serial.strip()) or "default"
    return f"SGMDisplayMirror_logcat_{safe_serial}_{timestamp}.log"
