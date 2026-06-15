from __future__ import annotations

from PyQt6.QtWidgets import QPlainTextEdit

# --- 1. 补充导入 QTextEdit、QColor、QTextCharFormat、QTextCursor ---
from PyQt6.QtWidgets import QPlainTextEdit, QTextEdit
from PyQt6.QtGui import QColor, QTextCharFormat, QTextCursor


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

    # --- 2. 新增高亮搜索方法 ---
    def search_and_highlight(self, search_text: str) -> None:
        # 每次搜索前清除之前的 ExtraSelections 高亮
        self.setExtraSelections([])
        
        if not search_text:
            return

        # 设置高亮格式：字体颜色为红色
        highlight_format = QTextCharFormat()
        highlight_format.setForeground(QColor("red"))
        # 如果你想让它更醒目，还可以加背景色，比如：
        # highlight_format.setBackground(QColor("yellow"))

        selections = []
        
        # 保存当前的光标位置，避免搜索后文档自动滚到底部或顶部
        original_cursor = self.textCursor()
        
        # 将光标移动到文档开头，准备进行全局向后查找
        self.moveCursor(QTextCursor.MoveOperation.Start)
        
        # 循环调用 find 进行模糊匹配查找
        while self.find(search_text):
            selection = QTextEdit.ExtraSelection()
            selection.format = highlight_format
            selection.cursor = self.textCursor()
            selections.append(selection)
            
        # 应用所有记录的高亮选择
        self.setExtraSelections(selections)
        
        # 恢复光标位置
        self.setTextCursor(original_cursor)

