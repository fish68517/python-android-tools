from __future__ import annotations

from PyQt6.QtWidgets import QPlainTextEdit


class OutputConsole(QPlainTextEdit):
    def __init__(self):
        super().__init__()
        self.setReadOnly(True)

    def append_section(self, title: str, text: str) -> None:
        self.appendPlainText(f"\n===== {title} =====")
        if text:
            self.appendPlainText(text)

    def clear_output(self) -> None:
        self.clear()

