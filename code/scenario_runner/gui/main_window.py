from __future__ import annotations

import logging
import os
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QProcess, QProcessEnvironment, QSettings, QTimer, Qt, QUrl
from PySide6.QtGui import QCloseEvent, QDesktopServices, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStatusBar,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from scenario_runner import __version__
from scenario_runner.gui.scenario_analysis import build_scenario_analysis
from scenario_runner.gui.scenario_view import (
    ScenarioSummary,
    flatten_variables,
    load_profile_view,
    scan_scenarios,
)
from scenario_runner.gui.styles import APP_STYLE
from scenario_runner.variables import VariableResolver


class MainWindow(QMainWindow):
    def __init__(
        self,
        *,
        app_dir: Path,
        gui_log_path: Path,
        logger: logging.Logger,
        settings: QSettings | None = None,
    ) -> None:
        super().__init__()
        self.app_dir = app_dir.resolve()
        self.gui_log_path = gui_log_path.resolve()
        self.logger = logger
        self.settings = settings or QSettings("CanTestRunner", "ScenarioRunnerGUI")
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.process.readyReadStandardOutput.connect(self._read_process_output)
        self.process.started.connect(self._process_started)
        self.process.finished.connect(self._process_finished)
        self.process.errorOccurred.connect(self._process_error)
        self.current_scenario: ScenarioSummary | None = None
        self._scenario_summaries: list[ScenarioSummary] = []
        self._original_variable_values: dict[str, str] = {}
        self._active_command: str | None = None
        self.latest_report_dir: Path | None = self._find_latest_report()

        self.setWindowTitle(f"CanTestRunner - YAML 场景测试工作台 {__version__}")
        self.setMinimumSize(1180, 720)
        self.resize(1480, 900)
        self.setStyleSheet(APP_STYLE)
        self._build_ui()
        self._restore_window_state()
        self.refresh_scenarios()
        self._update_action_state()

    def _build_ui(self) -> None:
        root = QWidget(self)
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        root_layout.addWidget(self._build_header())

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.addWidget(self._build_control_panel())
        self.splitter.addWidget(self._build_output_panel())
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 3)
        self.splitter.setSizes([390, 1050])
        root_layout.addWidget(self.splitter, 1)
        self.setCentralWidget(root)

        status_bar = QStatusBar(self)
        self.status_label = QLabel("就绪")
        self.progress_bar = QProgressBar()
        self.progress_bar.setFixedWidth(180)
        self.progress_bar.setRange(0, 1)
        self.progress_bar.setValue(1)
        status_bar.addWidget(self.status_label, 1)
        status_bar.addPermanentWidget(self.progress_bar)
        self.setStatusBar(status_bar)

    def _build_header(self) -> QFrame:
        frame = QFrame()
        frame.setObjectName("HeaderFrame")
        layout = QHBoxLayout(frame)
        layout.setContentsMargins(24, 16, 24, 16)
        title_layout = QVBoxLayout()
        title_layout.setSpacing(2)
        title = QLabel("CanTestRunner")
        title.setObjectName("TitleLabel")
        subtitle = QLabel("通用 YAML 场景测试工作台 · ADB / Logcat / Broadcast / ContentProvider")
        subtitle.setObjectName("SubtitleLabel")
        title_layout.addWidget(title)
        title_layout.addWidget(subtitle)
        layout.addLayout(title_layout)
        layout.addStretch(1)
        version = QLabel(f"v{__version__}")
        version.setObjectName("SubtitleLabel")
        layout.addWidget(version)
        return frame

    def _build_control_panel(self) -> QWidget:
        scroll_area = QScrollArea()
        scroll_area.setObjectName("ControlScrollArea")
        scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        scroll_area.setWidgetResizable(True)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll_area.setMinimumWidth(340)

        container = QWidget()
        container.setMinimumWidth(340)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(14, 14, 8, 14)
        layout.setSpacing(10)
        layout.setSizeConstraint(QLayout.SizeConstraint.SetMinAndMaxSize)

        scenario_card = _card()
        scenario_layout = QVBoxLayout(scenario_card)
        scenario_layout.setContentsMargins(14, 12, 14, 14)
        scenario_layout.addWidget(_section_title("场景选择"))

        directory_row = QHBoxLayout()
        self.scenario_dir_edit = QLineEdit(str(self._initial_scenario_dir()))
        self.scenario_dir_edit.setObjectName("ScenarioDirectoryEdit")
        self.scenario_dir_edit.setToolTip("包含 YAML 场景文件的目录")
        self.scenario_dir_edit.setCursorPosition(0)
        self.scenario_dir_edit.returnPressed.connect(self.refresh_scenarios)
        browse_button = QPushButton("浏览")
        browse_button.clicked.connect(self._browse_scenario_dir)
        refresh_button = QPushButton("刷新")
        refresh_button.clicked.connect(self.refresh_scenarios)
        directory_row.addWidget(self.scenario_dir_edit, 1)
        directory_row.addWidget(browse_button)
        directory_row.addWidget(refresh_button)
        scenario_layout.addLayout(directory_row)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("按名称或路径筛选场景")
        self.search_edit.textChanged.connect(self._filter_scenarios)
        scenario_layout.addWidget(self.search_edit)

        self.scenario_list = QListWidget()
        self.scenario_list.setObjectName("ScenarioList")
        self.scenario_list.setMinimumHeight(110)
        self.scenario_list.setWordWrap(True)
        self.scenario_list.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.scenario_list.currentItemChanged.connect(self._scenario_selected)
        scenario_layout.addWidget(self.scenario_list, 1)
        layout.addWidget(scenario_card, 3)

        config_card = _card()
        config_layout = QVBoxLayout(config_card)
        config_layout.setContentsMargins(14, 12, 14, 14)
        config_layout.addWidget(_section_title("运行配置"))

        self.scenario_name_label = QLabel("尚未选择场景")
        self.scenario_name_label.setWordWrap(True)
        name_font = self.scenario_name_label.font()
        name_font.setBold(True)
        self.scenario_name_label.setFont(name_font)
        config_layout.addWidget(self.scenario_name_label)
        self.description_label = QLabel("")
        self.description_label.setWordWrap(True)
        self.description_label.setStyleSheet("color: #657187;")
        config_layout.addWidget(self.description_label)

        profile_row = QHBoxLayout()
        profile_row.addWidget(QLabel("Profile"))
        self.profile_combo = QComboBox()
        self.profile_combo.setObjectName("ProfileCombo")
        self.profile_combo.currentTextChanged.connect(self._profile_changed)
        profile_row.addWidget(self.profile_combo, 1)
        reset_button = QPushButton("重置参数")
        reset_button.clicked.connect(self._reload_profile_variables)
        profile_row.addWidget(reset_button)
        config_layout.addLayout(profile_row)

        self.variables_table = QTableWidget(0, 2)
        self.variables_table.setObjectName("VariablesTable")
        self.variables_table.setHorizontalHeaderLabels(["参数", "值（YAML）"])
        self.variables_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.ResizeToContents
        )
        self.variables_table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.Stretch
        )
        self.variables_table.verticalHeader().setVisible(False)
        self.variables_table.setAlternatingRowColors(True)
        self.variables_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.variables_table.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked
            | QAbstractItemView.EditTrigger.SelectedClicked
            | QAbstractItemView.EditTrigger.EditKeyPressed
        )
        self.variables_table.setMinimumHeight(125)
        config_layout.addWidget(self.variables_table, 1)

        self.dry_run_checkbox = QCheckBox("Dry-run：不向设备发送 ADB")
        self.dry_run_checkbox.setObjectName("DryRunCheckBox")
        config_layout.addSpacing(8)
        config_layout.addWidget(self.dry_run_checkbox)
        layout.addWidget(config_card)

        action_card = _card()
        action_layout = QVBoxLayout(action_card)
        action_layout.setContentsMargins(14, 12, 14, 14)
        action_layout.addWidget(_section_title("执行操作"))
        first_row = QHBoxLayout()
        self.validate_button = QPushButton("校验场景")
        self.validate_button.clicked.connect(lambda: self._start_command("validate"))
        self.doctor_button = QPushButton("设备诊断")
        self.doctor_button.clicked.connect(lambda: self._start_command("doctor"))
        self.test_bridge_button = QPushButton("检测 TestBridge")
        self.test_bridge_button.clicked.connect(self._start_test_bridge_check)
        first_row.addWidget(self.validate_button)
        first_row.addWidget(self.doctor_button)
        first_row.addWidget(self.test_bridge_button)
        action_layout.addLayout(first_row)
        second_row = QHBoxLayout()
        self.run_button = QPushButton("运行场景")
        self.run_button.setObjectName("PrimaryButton")
        self.run_button.clicked.connect(lambda: self._start_command("run"))
        self.stop_button = QPushButton("停止")
        self.stop_button.setObjectName("DangerButton")
        self.stop_button.clicked.connect(self._stop_process)
        second_row.addWidget(self.run_button, 2)
        second_row.addWidget(self.stop_button, 1)
        action_layout.addLayout(second_row)
        layout.addWidget(action_card)
        scroll_area.setWidget(container)
        return scroll_area

    def _build_output_panel(self) -> QWidget:
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(8, 14, 14, 14)
        layout.setSpacing(10)

        output_card = _card()
        output_layout = QVBoxLayout(output_card)
        output_layout.setContentsMargins(14, 12, 14, 14)
        toolbar = QHBoxLayout()
        toolbar.addWidget(_section_title("实时输出"))
        toolbar.addStretch(1)
        clear_button = QPushButton("清除输出")
        clear_button.clicked.connect(self._clear_output)
        copy_button = QPushButton("复制输出")
        copy_button.clicked.connect(self._copy_output)
        self.open_report_button = QPushButton("打开最新报告")
        self.open_report_button.clicked.connect(self._open_latest_report)
        open_log_button = QPushButton("打开日志目录")
        open_log_button.clicked.connect(self._open_logs)
        toolbar.addWidget(clear_button)
        toolbar.addWidget(copy_button)
        toolbar.addWidget(self.open_report_button)
        toolbar.addWidget(open_log_button)
        output_layout.addLayout(toolbar)

        self.command_label = QLabel("等待执行命令")
        self.command_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.command_label.setStyleSheet("color: #657187;")
        self.command_label.setWordWrap(True)
        output_layout.addWidget(self.command_label)

        self.output_edit = QPlainTextEdit()
        self.output_edit.setObjectName("OutputEdit")
        self.output_edit.setReadOnly(True)
        self.output_edit.document().setMaximumBlockCount(10000)
        output_font = QFont("Consolas")
        output_font.setStyleHint(QFont.StyleHint.Monospace)
        self.output_edit.setFont(output_font)
        output_layout.addWidget(self.output_edit, 1)

        shortcut_row = QHBoxLayout()
        open_scenario_button = QPushButton("打开场景目录")
        open_scenario_button.clicked.connect(self._open_scenario_directory)
        open_reports_button = QPushButton("打开报告目录")
        open_reports_button.clicked.connect(self._open_reports_directory)
        shortcut_row.addWidget(open_scenario_button)
        shortcut_row.addWidget(open_reports_button)
        shortcut_row.addStretch(1)
        output_layout.addLayout(shortcut_row)
        layout.addWidget(output_card, 1)
        return container

    def refresh_scenarios(self) -> None:
        root = Path(self.scenario_dir_edit.text().strip()).expanduser()
        previous = self.current_scenario.path if self.current_scenario else None
        if previous is None:
            stored_scenario = self.settings.value("last_scenario", "", type=str)
            previous = Path(stored_scenario).resolve() if stored_scenario else None
        summaries, errors = scan_scenarios(root)
        self._scenario_summaries = summaries
        self.scenario_list.clear()
        selected_item: QListWidgetItem | None = None
        for summary in summaries:
            item = QListWidgetItem(f"{summary.name}\n{summary.relative_path}")
            item.setData(Qt.ItemDataRole.UserRole, str(summary.path))
            item.setToolTip(summary.description or summary.relative_path)
            self.scenario_list.addItem(item)
            if previous and summary.path == previous:
                selected_item = item
        self.settings.setValue("scenario_dir", str(root.resolve()))
        self._append_output(f"[GUI] 已扫描场景目录：{root.resolve()}")
        self._append_output(f"[GUI] 有效场景：{len(summaries)}，无效场景：{len(errors)}")
        for error in errors:
            self._append_output(f"[GUI][ERROR] {error}")
        if selected_item:
            self.scenario_list.setCurrentItem(selected_item)
        elif self.scenario_list.count() > 0:
            self.scenario_list.setCurrentRow(0)
        else:
            self.current_scenario = None
            self._clear_scenario_details()
        self._filter_scenarios(self.search_edit.text())
        self._update_action_state()

    def _scenario_selected(
        self,
        current: QListWidgetItem | None,
        previous: QListWidgetItem | None,
    ) -> None:
        del previous
        if current is None:
            self.current_scenario = None
            self._clear_scenario_details()
            self._update_action_state()
            return
        path = Path(str(current.data(Qt.ItemDataRole.UserRole))).resolve()
        self.current_scenario = next(
            (summary for summary in self._scenario_summaries if summary.path == path),
            None,
        )
        if not self.current_scenario:
            return
        self.settings.setValue("last_scenario", str(path))
        self.scenario_name_label.setText(self.current_scenario.name)
        self.description_label.setText(
            self.current_scenario.description or self.current_scenario.relative_path
        )
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        self.profile_combo.addItems(list(self.current_scenario.profiles))
        self.profile_combo.blockSignals(False)
        self._reload_profile_variables()
        self._update_action_state()

    def _profile_changed(self, profile: str) -> None:
        if profile and self.current_scenario:
            self._reload_profile_variables()

    def _reload_profile_variables(self) -> None:
        if not self.current_scenario or not self.profile_combo.currentText():
            self.variables_table.setRowCount(0)
            return
        try:
            scenario = load_profile_view(
                self.current_scenario.path,
                self.profile_combo.currentText(),
            )
            variables = flatten_variables(scenario.get("variables", {}))
        except Exception as error:
            self._append_output(f"[GUI][ERROR] 加载场景参数失败：{error}")
            self.variables_table.setRowCount(0)
            return
        self.variables_table.setRowCount(len(variables))
        self._original_variable_values = dict(variables)
        for row, (name, value) in enumerate(variables):
            name_item = QTableWidgetItem(name)
            name_item.setFlags(name_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            value_item = QTableWidgetItem(value)
            self.variables_table.setItem(row, 0, name_item)
            self.variables_table.setItem(row, 1, value_item)
        self.variables_table.resizeRowsToContents()

    def _start_command(self, command: str) -> None:
        if not self.current_scenario:
            QMessageBox.warning(self, "未选择场景", "请先选择一个 YAML 场景。")
            return
        if self.process.state() != QProcess.ProcessState.NotRunning:
            return
        program, prefix = self._cli_command()
        if not program:
            return
        args = prefix + [
            command,
            "--scenario",
            str(self.current_scenario.path),
            "--profile",
            self.profile_combo.currentText() or "default",
        ]
        for override in self._variable_overrides():
            args.extend(["--set", override])
        if command == "run":
            args.extend(["--reports", str(self.app_dir / "reports")])
            if self.dry_run_checkbox.isChecked():
                args.append("--dry-run")

        self._append_output("")
        self._append_output(f"[GUI] 开始执行：{command}")
        self._append_output(f"[GUI] 场景：{self.current_scenario.path}")
        self._active_command = command
        preview = subprocess.list2cmdline([program, *args])
        self.command_label.setText(preview)
        self.logger.info(
            "START_PROCESS command=%s scenario=%s profile=%s",
            command,
            self.current_scenario.path,
            self.profile_combo.currentText(),
        )
        self.process.setProcessEnvironment(self._process_environment())
        self.process.setWorkingDirectory(str(self.app_dir))
        self.process.setProgram(program)
        self.process.setArguments(args)
        self.process.start()
        self._update_action_state()

    def _start_test_bridge_check(self) -> None:
        if self.process.state() != QProcess.ProcessState.NotRunning:
            return
        program, prefix = self._cli_command()
        if not program:
            return
        args = prefix + ["testbridge"]
        args.extend(self._test_bridge_target_args())
        self._append_output("")
        self._append_output("[GUI] 开始检测：TestBridge")
        self._active_command = "testbridge"
        preview = subprocess.list2cmdline([program, *args])
        self.command_label.setText(preview)
        self.logger.info("START_PROCESS command=testbridge")
        self.process.setProcessEnvironment(self._process_environment())
        self.process.setWorkingDirectory(str(self.app_dir))
        self.process.setProgram(program)
        self.process.setArguments(args)
        self.process.start()
        self._update_action_state()

    def _cli_command(self) -> tuple[str, list[str]]:
        if getattr(sys, "frozen", False):
            cli_path = self.app_dir / "ScenarioRunner.exe"
            if not cli_path.is_file():
                message = f"未找到 CLI 程序：{cli_path}"
                self._append_output(f"[GUI][ERROR] {message}")
                QMessageBox.critical(self, "CLI 缺失", message)
                return "", []
            return str(cli_path), []
        return sys.executable, ["-m", "scenario_runner"]

    def _process_environment(self) -> QProcessEnvironment:
        environment = QProcessEnvironment.systemEnvironment()
        environment.insert("PYTHONUTF8", "1")
        environment.insert("PYTHONIOENCODING", "utf-8")
        if not getattr(sys, "frozen", False):
            code_dir = Path(__file__).resolve().parents[2]
            existing = environment.value("PYTHONPATH", "")
            python_path = str(code_dir) if not existing else f"{code_dir}{os.pathsep}{existing}"
            environment.insert("PYTHONPATH", python_path)
        return environment

    def _variable_overrides(self) -> list[str]:
        overrides: list[str] = []
        for row in range(self.variables_table.rowCount()):
            name_item = self.variables_table.item(row, 0)
            value_item = self.variables_table.item(row, 1)
            if not name_item or not value_item:
                continue
            name = name_item.text().strip()
            value = value_item.text().strip()
            if value != self._original_variable_values.get(name, ""):
                overrides.append(f"{name}={value}")
        return overrides

    def _test_bridge_target_args(self) -> list[str]:
        if not self.current_scenario or not self.profile_combo.currentText():
            return []
        try:
            scenario = load_profile_view(
                self.current_scenario.path,
                self.profile_combo.currentText(),
            )
            resolver = VariableResolver(
                scenario.get("variables", {}),
                profile=scenario.get("_profile", {}),
                runtime={"run_id": "TESTBRIDGE", "report_dir": "reports/TESTBRIDGE"},
                overrides=self._variable_overrides(),
            )
            adapters = resolver.resolve(scenario.get("adapters", {}))
        except Exception as error:
            self._append_output(f"[GUI][WARN] 读取当前场景 ADB 配置失败，使用默认 adb：{error}")
            return []

        for config in adapters.values():
            if not isinstance(config, dict):
                continue
            if str(config.get("type", "")).startswith("android"):
                args: list[str] = []
                adb_path = str(config.get("adb_path", "adb"))
                if adb_path and adb_path != "adb":
                    args.extend(["--adb", adb_path])
                serial = config.get("serial")
                if serial:
                    args.extend(["--serial", str(serial)])
                return args
        return []

    def _process_started(self) -> None:
        self.status_label.setText("正在执行")
        self.progress_bar.setRange(0, 0)
        self._append_output(f"[GUI] 子进程已启动，PID={self.process.processId()}")
        self._update_action_state()

    def _read_process_output(self) -> None:
        data = bytes(self.process.readAllStandardOutput())
        if not data:
            return
        text = _decode_process_bytes(data)
        for line in text.splitlines():
            self._append_output(line)
            if line.startswith("Report:"):
                report_path = Path(line.split(":", 1)[1].strip())
                if report_path.is_dir():
                    self.latest_report_dir = report_path

    def _process_finished(self, exit_code: int, exit_status: QProcess.ExitStatus) -> None:
        self._read_process_output()
        normal = exit_status == QProcess.ExitStatus.NormalExit
        label = "执行成功" if normal and exit_code == 0 else "执行失败"
        self.status_label.setText(f"{label}，退出码 {exit_code}")
        self.progress_bar.setRange(0, 1)
        self.progress_bar.setValue(1 if exit_code == 0 else 0)
        self._append_output(f"[GUI] {label}，退出码={exit_code}")
        if self._active_command == "validate" and normal and exit_code == 0:
            self._append_validate_analysis()
        self._active_command = None
        self.logger.info(
            "PROCESS_FINISHED exit_code=%s exit_status=%s",
            exit_code,
            exit_status.name,
        )
        self.latest_report_dir = self.latest_report_dir or self._find_latest_report()
        self._update_action_state()

    def _append_validate_analysis(self) -> None:
        if not self.current_scenario:
            return
        try:
            analysis = build_scenario_analysis(
                self.current_scenario.path,
                self.profile_combo.currentText() or "default",
                self._variable_overrides(),
            )
        except Exception as error:
            self._append_output(f"[GUI][ERROR] 生成场景分析失败：{error}")
            return
        self._append_output("")
        for line in analysis.splitlines():
            self._append_output(line)

    def _process_error(self, error: QProcess.ProcessError) -> None:
        self._append_output(f"[GUI][ERROR] 子进程错误：{error.name}，{self.process.errorString()}")
        self.logger.error("PROCESS_ERROR error=%s detail=%s", error.name, self.process.errorString())
        self.status_label.setText("进程启动失败")
        self.progress_bar.setRange(0, 1)
        self.progress_bar.setValue(0)
        self._active_command = None
        self._update_action_state()

    def _stop_process(self) -> None:
        if self.process.state() == QProcess.ProcessState.NotRunning:
            return
        self._append_output("[GUI] 正在停止场景进程...")
        self.logger.warning("STOP_PROCESS pid=%s", self.process.processId())
        self.process.terminate()
        QTimer.singleShot(3000, self._kill_process_if_needed)

    def _kill_process_if_needed(self) -> None:
        if self.process.state() != QProcess.ProcessState.NotRunning:
            self._append_output("[GUI] 进程未在 3 秒内退出，执行强制终止。")
            self._force_kill_process_tree()

    def _force_kill_process_tree(self) -> None:
        process_id = int(self.process.processId())
        if os.name == "nt" and process_id > 0:
            completed = subprocess.run(
                ["taskkill", "/PID", str(process_id), "/T", "/F"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=8,
                check=False,
                shell=False,
            )
            self.logger.warning(
                "FORCE_KILL_PROCESS_TREE pid=%s return_code=%s output=%s",
                process_id,
                completed.returncode,
                (completed.stdout or completed.stderr).strip(),
            )
        else:
            self.process.kill()

    def _browse_scenario_dir(self) -> None:
        selected = QFileDialog.getExistingDirectory(
            self,
            "选择 YAML 场景目录",
            self.scenario_dir_edit.text() or str(self.app_dir),
        )
        if selected:
            self.scenario_dir_edit.setText(selected)
            self.refresh_scenarios()

    def _filter_scenarios(self, text: str) -> None:
        keyword = text.strip().lower()
        for row in range(self.scenario_list.count()):
            item = self.scenario_list.item(row)
            item.setHidden(keyword not in item.text().lower())

    def _clear_scenario_details(self) -> None:
        self.scenario_name_label.setText("尚未选择场景")
        self.description_label.clear()
        self.profile_combo.clear()
        self.variables_table.setRowCount(0)
        self._original_variable_values.clear()

    def _clear_output(self) -> None:
        self.output_edit.clear()

    def _copy_output(self) -> None:
        QApplication.clipboard().setText(self.output_edit.toPlainText())
        self.status_label.setText("输出已复制到剪贴板")

    def _append_output(self, text: str) -> None:
        self.output_edit.appendPlainText(text)

    def _open_latest_report(self) -> None:
        report_dir = self.latest_report_dir or self._find_latest_report()
        if not report_dir or not report_dir.is_dir():
            QMessageBox.information(self, "暂无报告", "尚未找到运行报告。")
            return
        html_report = report_dir / "result.html"
        target = html_report if html_report.is_file() else report_dir
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))

    def _open_logs(self) -> None:
        self.gui_log_path.parent.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.gui_log_path.parent)))

    def _open_scenario_directory(self) -> None:
        path = Path(self.scenario_dir_edit.text().strip())
        path.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.resolve())))

    def _open_reports_directory(self) -> None:
        reports = self.app_dir / "reports"
        reports.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(reports)))

    def _update_action_state(self) -> None:
        running = self.process.state() != QProcess.ProcessState.NotRunning
        selected = self.current_scenario is not None
        for button in (self.validate_button, self.doctor_button, self.run_button):
            button.setEnabled(selected and not running)
        self.test_bridge_button.setEnabled(not running)
        self.stop_button.setEnabled(running)
        self.open_report_button.setEnabled(
            bool(self.latest_report_dir and self.latest_report_dir.is_dir())
        )

    def _find_latest_report(self) -> Path | None:
        reports = self.app_dir / "reports"
        if not reports.is_dir():
            return None
        directories = [path for path in reports.iterdir() if path.is_dir()]
        return max(directories, key=lambda path: path.stat().st_mtime, default=None)

    def _initial_scenario_dir(self) -> Path:
        stored = self.settings.value("scenario_dir", "", type=str)
        if stored and Path(stored).is_dir():
            return Path(stored)
        return self.app_dir / "scenarios"

    def _restore_window_state(self) -> None:
        geometry = self.settings.value("window_geometry")
        if geometry:
            self.restoreGeometry(geometry)
        splitter_state = self.settings.value("splitter_state")
        if splitter_state:
            self.splitter.restoreState(splitter_state)

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.process.state() != QProcess.ProcessState.NotRunning:
            answer = QMessageBox.question(
                self,
                "任务仍在运行",
                "场景任务仍在运行，是否停止任务并退出？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self._force_kill_process_tree()
            self.process.waitForFinished(2000)
        self.settings.setValue("window_geometry", self.saveGeometry())
        self.settings.setValue("splitter_state", self.splitter.saveState())
        event.accept()


def _card() -> QFrame:
    frame = QFrame()
    frame.setObjectName("Card")
    frame.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
    return frame


def _section_title(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("SectionTitle")
    return label


def _decode_process_bytes(data: bytes) -> str:
    for encoding in ("utf-8", "utf-8-sig", "gbk", "cp936", "mbcs"):
        try:
            return data.decode(encoding)
        except (LookupError, UnicodeDecodeError):
            continue
    return data.decode("utf-8", errors="replace")
