APP_STYLE = """
QMainWindow, QWidget {
    background: #f5f7fb;
    color: #172033;
    font-family: "Microsoft YaHei UI", "Segoe UI";
    font-size: 13px;
}
QLabel, QCheckBox {
    background: transparent;
}
QFrame#HeaderFrame {
    background: #16243a;
    border: none;
}
QLabel#TitleLabel {
    color: #ffffff;
    font-size: 22px;
    font-weight: 700;
}
QLabel#SubtitleLabel {
    color: #aebbd0;
}
QFrame#Card {
    background: #ffffff;
    border: 1px solid #dfe5ee;
    border-radius: 8px;
}
QLabel#SectionTitle {
    color: #172033;
    font-size: 15px;
    font-weight: 700;
}
QLineEdit, QComboBox, QTableWidget, QListWidget, QPlainTextEdit {
    background: #ffffff;
    border: 1px solid #cfd7e3;
    border-radius: 5px;
    padding: 6px;
    selection-background-color: #2563eb;
    selection-color: #ffffff;
}
QLineEdit:focus, QComboBox:focus, QTableWidget:focus, QListWidget:focus {
    border: 1px solid #2563eb;
}
QPushButton {
    background: #ffffff;
    border: 1px solid #c9d2df;
    border-radius: 5px;
    padding: 7px 13px;
    color: #24324a;
}
QPushButton:hover {
    background: #eef3fb;
    border-color: #9eacc0;
}
QPushButton:disabled {
    color: #9ba6b5;
    background: #f2f4f7;
}
QPushButton#PrimaryButton {
    color: #ffffff;
    background: #2563eb;
    border-color: #2563eb;
    font-weight: 700;
}
QPushButton#PrimaryButton:hover {
    background: #1d4ed8;
}
QPushButton#DangerButton {
    color: #b42318;
    border-color: #f1b7b2;
}
QHeaderView::section {
    background: #eef2f7;
    border: none;
    border-bottom: 1px solid #d7dee8;
    padding: 7px;
    font-weight: 700;
}
QPlainTextEdit#OutputEdit {
    background: #111827;
    color: #d9e2f1;
    border: 1px solid #293548;
    font-family: Consolas, "Microsoft YaHei UI";
    font-size: 12px;
}
QProgressBar {
    border: 1px solid #cfd7e3;
    border-radius: 4px;
    background: #ffffff;
    text-align: center;
}
QProgressBar::chunk {
    background: #2563eb;
    border-radius: 3px;
}
QStatusBar {
    background: #ffffff;
    border-top: 1px solid #dfe5ee;
}
QSplitter::handle {
    background: #e0e5ed;
    width: 2px;
}
"""
