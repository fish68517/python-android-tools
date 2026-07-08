from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QTextCharFormat, QTextCursor
from PyQt6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLineEdit,
    QPlainTextEdit,
    QTextEdit,
    QVBoxLayout,
)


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

    def search_and_highlight(self, search_text: str) -> None:
        self.setExtraSelections([])
        if not search_text:
            return

        highlight_format = QTextCharFormat()
        highlight_format.setForeground(QColor("red"))

        selections = []
        original_cursor = self.textCursor()
        self.moveCursor(QTextCursor.MoveOperation.Start)

        while self.find(search_text):
            selection = QTextEdit.ExtraSelection()
            selection.format = highlight_format
            selection.cursor = self.textCursor()
            selections.append(selection)

        self.setExtraSelections(selections)
        self.setTextCursor(original_cursor)


class LocalApkAnalysisDialog(QDialog):
    def __init__(self, parent=None, default_query: str = ""):
        super().__init__(parent)
        self.setWindowTitle("分析本地 APK")
        self.resize(640, 220)

        layout = QVBoxLayout(self)

        self.instructions = QPlainTextEdit()
        self.instructions.setReadOnly(True)
        self.instructions.setPlainText(
            "请输入分析项。下面示例可直接用鼠标复制：\n"
            "<string name=\"three_fingers_drag\">\n"
            "一起看\n"
            "versionName\n"
            "uses-permission\n"
            "application-label"
        )
        self.instructions.setMaximumHeight(110)
        self.instructions.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.TextSelectableByKeyboard
        )

        self.query_input = QLineEdit(default_query)
        self.query_input.setPlaceholderText(
            "输入字符串内容、string 名称、versionName、uses-permission 等"
        )

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout.addWidget(self.instructions)
        layout.addWidget(self.query_input)
        layout.addWidget(buttons)

    def query(self) -> str:
        return self.query_input.text().strip()


class AdbCommandEditorDialog(QDialog):
    def __init__(self, parent=None, initial_text: str = ""):
        super().__init__(parent)
        self.setWindowTitle("回写指令")
        self.resize(820, 560)

        layout = QVBoxLayout(self)

        self.editor = QPlainTextEdit()
        self.editor.setPlainText(initial_text)
        self.editor.setPlaceholderText(
            "请输入或编辑 adb_commands.txt 的内容。支持多行。"
        )

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout.addWidget(self.editor)
        layout.addWidget(buttons)

    def content(self) -> str:
        return self.editor.toPlainText()
