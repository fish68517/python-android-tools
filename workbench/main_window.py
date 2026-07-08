from __future__ import annotations

import os
import subprocess
from pathlib import Path

from PyQt6.QtCore import QStandardPaths, Qt
from PyQt6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,  # <--- 增加这行
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from .commands import CommandRequest, ToolCommandBuilder
from .apk_analysis import analyze_local_apk as analyze_local_apk_file, discover_aapt2
from .config import WorkbenchConfig
from .device_control import AdbDeviceController
from .diagnostics import system_apk_adb_commands
from .emulator_tools import (
    DEFAULT_AVD_HOME,
    apply_avd_environment,
    discover_emulator,
    guess_avd_names,
    launch_emulator,
    list_avds,
)
from .file_transfer import FileTransferDialog
from .log_capture import LogCaptureSession, default_log_filename
from .widgets import AdbCommandEditorDialog, LocalApkAnalysisDialog, OutputConsole
from .workers import (
    CommandWorker,
    DeviceWorkflowWorker,
    LogcatWorker,
    creation_flags,
)


class MainWindow(QMainWindow):
    def __init__(self, root: Path):
        super().__init__()
        self.root = root
        self.config = WorkbenchConfig(root)
        self.workers: list[CommandWorker] = []
        self.transfer_dialogs: list[FileTransferDialog] = []
        self.logcat_worker: LogcatWorker | None = None
        self.device_worker: DeviceWorkflowWorker | None = None
        self.log_capture = LogCaptureSession()
        self.setWindowTitle("SGMDisplayMirror 多屏调试工作台")
        self.resize(1400, 800)
        self.build_ui()
        self.load_config()

    def build_ui(self) -> None:
        root = QWidget()
        layout = QHBoxLayout(root)

        operations = QWidget()
        operations_layout = QVBoxLayout(operations)
        operations_layout.setContentsMargins(0, 0, 0, 0)
        operations_layout.addWidget(self.build_paths_group())
        operations_layout.addWidget(self.build_emulator_group())
        operations_layout.addWidget(self.build_apk_deploy_group())
        operations_layout.addWidget(self.build_scrcpy_group())
        operations_layout.addWidget(self.build_debug_group())
        operations_layout.addStretch(1)

        operations_scroll = QScrollArea()
        operations_scroll.setWidgetResizable(True)
        operations_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        operations_scroll.setWidget(operations)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(operations_scroll)
        splitter.addWidget(self.build_output_group())
        splitter.setChildrenCollapsible(False)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 3)
        splitter.setSizes([350, 1050])
        layout.addWidget(splitter)
        self.setCentralWidget(root)

    def build_paths_group(self) -> QGroupBox:
        group = QGroupBox("设备与工具路径")
        layout = QGridLayout(group)
        self.adb_path = QLineEdit()
        self.scrcpy_path = QLineEdit()
        self.aapt2_path = QLineEdit()
        self.serial_combo = QComboBox()
        self.serial_combo.setEditable(True)
        refresh = QPushButton("刷新设备")
        refresh.clicked.connect(self.refresh_devices)
        save = QPushButton("保存配置")
        save.clicked.connect(self.save_config)
        browse_aapt2 = QPushButton("选择 aapt2")
        browse_aapt2.clicked.connect(self.browse_aapt2)

        layout.addWidget(QLabel("adb.exe"), 0, 0, 1, 2)
        layout.addWidget(self.adb_path, 1, 0, 1, 2)
        layout.addWidget(QLabel("scrcpy.exe"), 2, 0, 1, 2)
        layout.addWidget(self.scrcpy_path, 3, 0, 1, 2)
        layout.addWidget(QLabel("aapt2.exe"), 4, 0, 1, 2)
        layout.addWidget(self.aapt2_path, 5, 0)
        layout.addWidget(browse_aapt2, 5, 1)
        layout.addWidget(QLabel("serial"), 6, 0, 1, 2)
        layout.addWidget(self.serial_combo, 7, 0, 1, 2)
        layout.addWidget(refresh, 8, 0)
        layout.addWidget(save, 8, 1)
        layout.setColumnStretch(0, 3)
        layout.setColumnStretch(1, 1)
        return group

    def build_emulator_group(self) -> QGroupBox:
        group = QGroupBox("Android 模拟器")
        layout = QGridLayout(group)
        self.emulator_path = QLineEdit()
        self.avd_home_path = QLineEdit()
        self.aaos_avd_combo = QComboBox()
        self.aaos_avd_combo.setEditable(True)
        self.phone_avd_combo = QComboBox()
        self.phone_avd_combo.setEditable(True)
        browse_emulator = QPushButton("选择 emulator")
        browse_emulator.clicked.connect(self.browse_emulator)
        browse_avd_home = QPushButton("选择 AVD 目录")
        browse_avd_home.clicked.connect(self.browse_avd_home)
        refresh_avds = QPushButton("刷新 AVD")
        refresh_avds.clicked.connect(self.refresh_avds)
        apply_avd_env = QPushButton("应用 AVD 环境")
        apply_avd_env.clicked.connect(self.apply_avd_environment_setting)

        layout.addWidget(QLabel("emulator.exe"), 0, 0, 1, 2)
        layout.addWidget(self.emulator_path, 1, 0)
        layout.addWidget(browse_emulator, 1, 1)
        layout.addWidget(QLabel("ANDROID_AVD_HOME"), 2, 0, 1, 2)
        layout.addWidget(self.avd_home_path, 3, 0)
        layout.addWidget(browse_avd_home, 3, 1)
        layout.addWidget(QLabel("AAOS AVD"), 4, 0, 1, 2)
        layout.addWidget(self.aaos_avd_combo, 5, 0, 1, 2)
        layout.addWidget(QLabel("手机 AVD"), 6, 0, 1, 2)
        layout.addWidget(self.phone_avd_combo, 7, 0, 1, 2)
        layout.addWidget(refresh_avds, 8, 0)
        layout.addWidget(apply_avd_env, 8, 1)
        layout.setColumnStretch(0, 3)
        layout.setColumnStretch(1, 1)
        return group

    def build_apk_deploy_group(self) -> QGroupBox:
        group = QGroupBox("SGMDisplayMirror APK 部署")
        layout = QGridLayout(group)
        self.apk_path = QLineEdit()
        browse_apk = QPushButton("选择 APK")
        browse_apk.clicked.connect(self.browse_apk)
        self.push_apk_button = QPushButton("push apk")
        self.push_apk_button.clicked.connect(self.push_apk)
        self.analyze_local_apk_button = QPushButton("分析本地 APK")
        self.analyze_local_apk_button.clicked.connect(self.analyze_local_apk)

        layout.addWidget(QLabel("本地 APK"), 0, 0, 1, 2)
        layout.addWidget(self.apk_path, 1, 0, 1, 2)
        layout.addWidget(browse_apk, 2, 0)
        layout.addWidget(self.push_apk_button, 2, 1)
        layout.addWidget(self.analyze_local_apk_button, 3, 0, 1, 2)
        return group

    def build_scrcpy_group(self) -> QGroupBox:
        group = QGroupBox("scrcpy 多屏操作")
        layout = QGridLayout(group)
        self.display_combo = QComboBox()
        self.virtual_width = QSpinBox()
        self.virtual_width.setRange(320, 8000)
        self.virtual_width.setValue(1920)
        self.virtual_height = QSpinBox()
        self.virtual_height.setRange(320, 8000)
        self.virtual_height.setValue(1080)
        self.virtual_dpi = QSpinBox()
        self.virtual_dpi.setRange(80, 1000)
        self.virtual_dpi.setValue(240)

        list_displays = QPushButton("列出 Displays")
        list_displays.clicked.connect(self.list_displays)
        open_display = QPushButton("打开选中屏")
        open_display.clicked.connect(self.open_display)
        new_display = QPushButton("创建 Virtual Display")
        new_display.clicked.connect(self.create_virtual_display)

        layout.addWidget(QLabel("display"), 0, 0, 1, 2)
        layout.addWidget(self.display_combo, 1, 0, 1, 2)
        layout.addWidget(list_displays, 2, 0)
        layout.addWidget(open_display, 2, 1)
        layout.addWidget(QLabel("宽"), 3, 0)
        layout.addWidget(QLabel("高"), 3, 1)
        layout.addWidget(self.virtual_width, 4, 0)
        layout.addWidget(self.virtual_height, 4, 1)
        layout.addWidget(QLabel("dpi"), 5, 0)
        layout.addWidget(self.virtual_dpi, 5, 1)
        layout.addWidget(new_display, 6, 0, 1, 2)
        return group

    def build_debug_group(self) -> QGroupBox:
        group = QGroupBox("诊断与调试")
        layout = QGridLayout(group)
        actions = [
            ("dumpsys display", self.dumpsys_display),
            ("dumpsys activity", self.dumpsys_activity),
            ("dumpsys window", self.dumpsys_window),
            ("dump topActivity", self.dump_top_activity),
            ("分析 APK", self.analyze_apk),
            ("Debug dump", self.debug_dump),
            ("Debug clear", self.debug_clear),
        ]
        columns = 1
        for index, (text, slot) in enumerate(actions):
            button = QPushButton(text)
            button.clicked.connect(slot)
            if slot == self.analyze_apk:
                self.analyze_apk_button = button
            layout.addWidget(button, index // columns, index % columns)
        self.start_logcat_button = QPushButton("启动 logcat")
        self.start_logcat_button.clicked.connect(self.start_logcat)
        self.stop_logcat_button = QPushButton("停止 logcat")
        self.stop_logcat_button.clicked.connect(self.stop_logcat)
        self.stop_logcat_button.setEnabled(False)
        self.export_log_button = QPushButton("导出 log")
        self.export_log_button.clicked.connect(self.export_log)
        self.export_log_button.setEnabled(False)
        self.reboot_device_button = QPushButton("重启车机")
        self.reboot_device_button.clicked.connect(self.reboot_device)
        self.restart_app_button = QPushButton("强制重启 SGMDisplayMirror")
        self.restart_app_button.clicked.connect(self.force_restart_app)
        for offset, button in enumerate(
            (
                self.start_logcat_button,
                self.stop_logcat_button,
                self.export_log_button,
                self.reboot_device_button,
                self.restart_app_button,
            ),
            start=len(actions),
        ):
            layout.addWidget(button, offset // columns, offset % columns)
        return group

    def build_output_group(self) -> QGroupBox:
        group = QGroupBox("输出")
        layout = QHBoxLayout(group)
        self.output = OutputConsole()
        layout.addWidget(self.output, 1)

        quick_actions = QGroupBox("快捷操作")
        quick_actions.setMinimumWidth(130)
        quick_actions.setMaximumWidth(190)
        quick_layout = QVBoxLayout(quick_actions)
        clear_output_button = QPushButton("清除输出")
        clear_output_button.clicked.connect(self.clear_output)
        # 新增搜索输出按钮
        search_output_button = QPushButton("搜索输出")
        search_output_button.clicked.connect(self.search_output)

        show_adb_commands_button = QPushButton("查看 ADB 指令")
        show_adb_commands_button.clicked.connect(self.show_adb_commands)
        edit_adb_commands_button = QPushButton("回写指令")
        edit_adb_commands_button.clicked.connect(self.edit_adb_commands)
        wifi_transfer_button = QPushButton("WiFi 传输")
        wifi_transfer_button.clicked.connect(self.open_wifi_transfer)
        bluetooth_transfer_button = QPushButton("蓝牙传输")
        bluetooth_transfer_button.clicked.connect(self.open_bluetooth_transfer)
        launch_aaos_button = QPushButton("启动 AAOS 模拟器")
        launch_aaos_button.clicked.connect(self.launch_aaos_emulator)
        launch_phone_button = QPushButton("启动手机模拟器")
        launch_phone_button.clicked.connect(self.launch_phone_emulator)
        quick_layout.addWidget(clear_output_button)
        quick_layout.addWidget(search_output_button)  # <--- 添加搜索按钮到布局
        quick_layout.addWidget(show_adb_commands_button)
        quick_layout.addWidget(edit_adb_commands_button)
        quick_layout.addWidget(wifi_transfer_button)
        quick_layout.addWidget(bluetooth_transfer_button)
        quick_layout.addWidget(launch_aaos_button)
        quick_layout.addWidget(launch_phone_button)
        quick_layout.addStretch(1)
        layout.addWidget(quick_actions)
        return group

    def load_config(self) -> None:
        data = self.config.data
        self.adb_path.setText(data.get("adb_path", "adb"))
        self.scrcpy_path.setText(data.get("scrcpy_path", "scrcpy"))
        configured_aapt2 = data.get("aapt2_path", "")
        discovered_aapt2 = discover_aapt2(configured_aapt2, (self.root,))
        self.aapt2_path.setText(
            str(discovered_aapt2) if discovered_aapt2 else configured_aapt2
        )
        avd_home_value = data.get("android_avd_home", "") or str(DEFAULT_AVD_HOME)
        self.avd_home_path.setText(avd_home_value)
        configured_emulator = data.get("emulator_path", "")
        discovered_emulator = discover_emulator(
            configured_emulator,
            Path(avd_home_value),
        )
        self.emulator_path.setText(
            str(discovered_emulator) if discovered_emulator else configured_emulator
        )
        self.apk_path.setText(
            self.default_apk_path()
            or data.get("apk_path", "")
            or r"E:\SGMDisplayMirror\presentation\build\outputs\apk\buick\debug\SGMDisplayMirror-buick.apk"
        )
        default_serial = data.get("default_serial", "")
        if default_serial:
            self.serial_combo.addItem(default_serial)
            self.serial_combo.setCurrentText(default_serial)
        self.display_combo.clear()
        for item in data.get("display_presets", []):
            self.display_combo.addItem(
                f"{item.get('name')} ({item.get('display_id')})",
                item.get("display_id"),
            )
        self.refresh_avds()

    def save_config(self) -> None:
        data = dict(self.config.data)
        data["adb_path"] = self.adb_path.text().strip()
        data["scrcpy_path"] = self.scrcpy_path.text().strip()
        data["aapt2_path"] = self.aapt2_path.text().strip()
        data["emulator_path"] = self.emulator_path.text().strip()
        data["android_avd_home"] = self.avd_home_path.text().strip()
        data["aaos_avd_name"] = self.aaos_avd_combo.currentText().strip()
        data["phone_avd_name"] = self.phone_avd_combo.currentText().strip()
        data["default_serial"] = self.serial()
        data["apk_path"] = self.apk_path.text().strip()
        for obsolete_key in (
            "apk_backup_dir",
            "apk_deploy_timeout_seconds",
            "quick_push_apk_path",
            "quick_push_timeout_seconds",
        ):
            data.pop(obsolete_key, None)
        self.config.save(data)
        self.append_output("config", f"saved: {self.config.path}")

    def serial(self) -> str:
        return self.serial_combo.currentText().strip()

    def default_apk_path(self) -> str:
        for directory in (self.root, *self.root.parents):
            if (directory / "settings.gradle").is_file():
                return str(
                    directory
                    / "presentation"
                    / "build"
                    / "outputs"
                    / "apk"
                    / "buick"
                    / "debug"
                    / "SGMDisplayMirror-buick.apk"
                )
        return r"E:\SGMDisplayMirror\presentation\build\outputs\apk\buick\debug\SGMDisplayMirror-buick.apk"

    def browse_apk(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "选择 SGMDisplayMirror APK",
            self.apk_path.text().strip(),
            "Android APK (*.apk);;All files (*.*)",
        )
        if file_path:
            self.apk_path.setText(file_path)

    def browse_aapt2(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "选择 Android SDK aapt2",
            self.aapt2_path.text().strip(),
            "aapt2 (aapt2.exe aapt2);;All files (*.*)",
        )
        if file_path:
            self.aapt2_path.setText(file_path)

    def browse_emulator(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "选择 Android Emulator",
            self.emulator_path.text().strip(),
            "emulator (emulator.exe);;All files (*.*)",
        )
        if file_path:
            self.emulator_path.setText(file_path)
            self.refresh_avds()

    def browse_avd_home(self) -> None:
        directory = QFileDialog.getExistingDirectory(
            self,
            "选择 ANDROID_AVD_HOME",
            self.avd_home_path.text().strip() or str(DEFAULT_AVD_HOME),
        )
        if directory:
            self.avd_home_path.setText(directory)

    def command_builder(self) -> ToolCommandBuilder:
        return ToolCommandBuilder(
            self.adb_path.text().strip(),
            self.scrcpy_path.text().strip(),
            self.serial(),
        )

    def run_request(self, request: CommandRequest) -> None:
        self.append_output(request.title, " ".join(request.argv))
        worker = CommandWorker(request)
        worker.finished_text.connect(self.append_output)
        worker.finished.connect(lambda: self.remove_worker(worker))
        self.workers.append(worker)
        worker.start()

    def remove_worker(self, worker: CommandWorker) -> None:
        if worker in self.workers:
            self.workers.remove(worker)

    def refresh_devices(self) -> None:
        command = [self.adb_path.text().strip() or "adb", "devices", "-l"]
        request = CommandRequest("adb devices", command)
        self.append_output(request.title, " ".join(request.argv))
        worker = CommandWorker(request)
        worker.finished_text.connect(self.on_devices_result)
        worker.finished.connect(lambda: self.remove_worker(worker))
        self.workers.append(worker)
        worker.start()

    def on_devices_result(self, title: str, text: str) -> None:
        self.append_output(title, text)
        current = self.serial()
        self.serial_combo.clear()
        if current:
            self.serial_combo.addItem(current)
        for line in text.splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[1] == "device":
                serial = parts[0]
                if self.serial_combo.findText(serial) == -1:
                    self.serial_combo.addItem(serial)
        if current:
            self.serial_combo.setCurrentText(current)

    def list_displays(self) -> None:
        command = self.command_builder().scrcpy("--list-displays")
        self.run_request(CommandRequest("scrcpy displays", command))

    def open_display(self) -> None:
        display_id = self.display_combo.currentData()
        if display_id is None:
            QMessageBox.warning(self, "缺少 display", "请先配置 display preset")
            return
        command = self.command_builder().scrcpy(f"--display-id={display_id}")
        self.append_output("scrcpy open", " ".join(command))
        subprocess.Popen(command, creationflags=creation_flags())

    def create_virtual_display(self) -> None:
        spec = (
            f"{self.virtual_width.value()}x{self.virtual_height.value()}"
            f"/{self.virtual_dpi.value()}"
        )
        command = self.command_builder().scrcpy(f"--new-display={spec}")
        self.append_output("scrcpy new display", " ".join(command))
        subprocess.Popen(command, creationflags=creation_flags())

    def dumpsys_display(self) -> None:
        self.run_request(self.command_builder().dumpsys_display())

    def dumpsys_activity(self) -> None:
        self.run_request(self.command_builder().dumpsys_activity())

    def dumpsys_window(self) -> None:
        self.run_request(self.command_builder().dumpsys_window())

    def dump_top_activity(self) -> None:
        self.run_request(self.command_builder().dump_top_activity())

    def analyze_apk(self) -> None:
        if self.device_worker:
            QMessageBox.information(self, "操作进行中", "请等待当前设备操作完成")
            return
        if not self.serial():
            QMessageBox.warning(self, "缺少设备", "请先选择或输入设备 serial")
            return
        aapt2_path = discover_aapt2(self.aapt2_path.text().strip(), (self.root,))
        if aapt2_path:
            self.aapt2_path.setText(str(aapt2_path))
        timeout = float(self.config.data.get("apk_analysis_timeout_seconds", 120))
        self.start_device_workflow(DeviceWorkflowWorker.ANALYZE_APK, timeout)

    def analyze_local_apk(self) -> None:
        local_apk = Path(self.apk_path.text().strip())
        if not local_apk.is_file():
            QMessageBox.warning(self, "APK 不存在", f"找不到本地 APK：\n{local_apk}")
            return
        if local_apk.suffix.lower() != ".apk":
            QMessageBox.warning(self, "文件类型错误", "请选择有效的 APK 文件")
            return
        aapt2_path = discover_aapt2(self.aapt2_path.text().strip(), (self.root,))
        if aapt2_path is None:
            QMessageBox.critical(
                self,
                "缺少 aapt2",
                "未找到 aapt2.exe。请先在“设备与工具路径”中配置 Android SDK build-tools 下的 aapt2.exe。",
            )
            return
        self.aapt2_path.setText(str(aapt2_path))
        dialog = LocalApkAnalysisDialog(self)
        if dialog.exec() != dialog.DialogCode.Accepted:
            return
        try:
            result = analyze_local_apk_file(aapt2_path, local_apk, dialog.query())
        except Exception as exc:
            QMessageBox.critical(self, "本地 APK 分析失败", str(exc))
            self.append_output("本地 APK 分析失败", str(exc))
            return
        self.append_output("本地 APK 分析结果", result)

    def show_adb_commands(self) -> None:
        self.append_output(
            "ADB 指令",
            system_apk_adb_commands(
                self.root / "adb_commands.txt",
                self.apk_path.text().strip(),
            ),
        )

    def edit_adb_commands(self) -> None:
        template_path = self.root / "adb_commands.txt"
        try:
            initial_text = template_path.read_text(encoding="utf-8")
        except OSError as exc:
            QMessageBox.critical(
                self,
                "打开失败",
                f"无法读取 adb_commands.txt：\n{template_path}\n\n{exc}",
            )
            return

        dialog = AdbCommandEditorDialog(self, initial_text)
        if dialog.exec() != dialog.DialogCode.Accepted:
            return

        try:
            template_path.write_text(dialog.content(), encoding="utf-8")
        except OSError as exc:
            QMessageBox.critical(
                self,
                "保存失败",
                f"无法写回 adb_commands.txt：\n{template_path}\n\n{exc}",
            )
            return

        self.append_output("adb commands", f"saved: {template_path}")
        QMessageBox.information(
            self,
            "保存完成",
            f"已写回 adb_commands.txt：\n{template_path}",
        )

    def refresh_avds(self) -> None:
        emulator_path = Path(self.emulator_path.text().strip())
        avd_home = Path(self.avd_home_path.text().strip() or str(DEFAULT_AVD_HOME))
        avd_names = list_avds(emulator_path, avd_home)
        self.populate_avd_combo(self.aaos_avd_combo, avd_names)
        self.populate_avd_combo(self.phone_avd_combo, avd_names)
        default_aaos, default_phone = guess_avd_names(avd_names)
        saved_aaos = self.resolve_saved_aaos_name(avd_names, default_aaos)
        saved_phone = self.config.data.get("phone_avd_name", "") or default_phone
        if saved_phone and saved_phone not in avd_names:
            saved_phone = default_phone
        self.aaos_avd_combo.setCurrentText(saved_aaos)
        self.phone_avd_combo.setCurrentText(saved_phone)
        self.append_output("emulator avds", ", ".join(avd_names) or "<none>")

    def populate_avd_combo(self, combo: QComboBox, avd_names: list[str]) -> None:
        current = combo.currentText().strip()
        combo.blockSignals(True)
        combo.clear()
        for avd_name in avd_names:
            combo.addItem(avd_name)
        if current:
            combo.setCurrentText(current)
        combo.blockSignals(False)

    def resolve_saved_aaos_name(
        self,
        avd_names: list[str],
        default_aaos: str,
    ) -> str:
        saved_aaos = self.config.data.get("aaos_avd_name", "").strip()
        if default_aaos == "automotive_API_33":
            if saved_aaos in ("", "Automotive_Ultrawide") or saved_aaos not in avd_names:
                return default_aaos
        if saved_aaos and saved_aaos in avd_names:
            return saved_aaos
        return default_aaos

    def apply_avd_environment_setting(self) -> None:
        target_home = Path(self.avd_home_path.text().strip() or str(DEFAULT_AVD_HOME))
        current_env_home = os.environ.get("ANDROID_AVD_HOME", "").strip()
        source_value = Path(current_env_home) if current_env_home else Path.home() / ".android" / "avd"
        try:
            result = apply_avd_environment(target_home, source_value)
        except Exception as exc:
            QMessageBox.critical(self, "AVD 环境应用失败", str(exc))
            return
        self.avd_home_path.setText(str(result.target_home))
        self.save_config()
        self.append_output(
            "avd environment",
            f"ANDROID_AVD_HOME={result.target_home}\n"
            f"source={result.source_home}\n"
            f"migrated_items={result.migrated_items}\n"
            "如 Android Studio 已打开，请重启后再创建或启动模拟器。",
        )
        QMessageBox.information(
            self,
            "AVD 环境已应用",
            f"ANDROID_AVD_HOME 已设置为：\n{result.target_home}\n\n"
            "如 Android Studio 已打开，请重启后再创建或启动模拟器。",
        )
        self.refresh_avds()

    def launch_aaos_emulator(self) -> None:
        self.launch_emulator_by_name(self.aaos_avd_combo.currentText().strip(), "AAOS")

    def launch_phone_emulator(self) -> None:
        self.launch_emulator_by_name(self.phone_avd_combo.currentText().strip(), "手机")

    def launch_emulator_by_name(self, avd_name: str, label: str) -> None:
        emulator_path = Path(self.emulator_path.text().strip())
        avd_home = Path(self.avd_home_path.text().strip() or str(DEFAULT_AVD_HOME))
        if not avd_name:
            QMessageBox.warning(self, "缺少 AVD", f"请先配置{label}模拟器名称")
            return
        try:
            launch_emulator(emulator_path, avd_name, avd_home)
        except Exception as exc:
            QMessageBox.critical(self, f"启动{label}模拟器失败", str(exc))
            return
        self.append_output(
            f"launch {label} emulator",
            f"emulator={emulator_path}\nANDROID_AVD_HOME={avd_home}\navd={avd_name}",
        )

    def open_wifi_transfer(self) -> None:
        self.open_file_transfer("wifi")

    def open_bluetooth_transfer(self) -> None:
        self.open_file_transfer("bluetooth")

    def open_file_transfer(self, transport: str) -> None:
        dialog = FileTransferDialog(
            self,
            transport,
            self.config.data,
            self.save_file_transfer_config,
        )
        dialog.finished.connect(
            lambda _result, transfer_dialog=dialog: self.remove_transfer_dialog(
                transfer_dialog
            )
        )
        self.transfer_dialogs.append(dialog)
        dialog.show()

    def remove_transfer_dialog(self, dialog: FileTransferDialog) -> None:
        if dialog in self.transfer_dialogs:
            self.transfer_dialogs.remove(dialog)

    def save_file_transfer_config(self, data: dict[str, object]) -> None:
        self.config.save(data)
        self.append_output("file transfer config", f"saved: {self.config.path}")

    def debug_dump(self) -> None:
        self.run_debug_command("dump")

    def debug_clear(self) -> None:
        self.run_debug_command("clear")

    def run_debug_command(self, command: str) -> None:
        request = self.command_builder().inspect_debug_receiver()
        self.append_output(request.title, " ".join(request.argv))
        worker = CommandWorker(request)
        worker.finished_text.connect(
            lambda title, text: self.on_debug_receiver_checked(command, title, text)
        )
        worker.finished.connect(lambda: self.remove_worker(worker))
        self.workers.append(worker)
        worker.start()

    def on_debug_receiver_checked(
        self,
        command: str,
        title: str,
        package_dump: str,
    ) -> None:
        self.append_output(title, package_dump)
        receiver = "com.patac.hmi.display.mirror.debugprovider.DebugMirrorCommandReceiver"
        action = "com.patac.hmi.display.mirror.DEBUG_COMMAND"
        if receiver not in package_dump or action not in package_dump:
            self.append_output(
                f"debug {command} 未执行",
                "当前设备上的 SGMDisplayMirror APK 未发现 debug-mirror-provider receiver/action。\n"
                "请确认 Android 主工程已将 debug-mirror-provider 打包进当前变体，"
                "并在 Manifest 中注册 DebugMirrorCommandReceiver。\n"
                "工作台移动位置不会影响该能力；该能力由车机 APK 内容决定。",
            )
            return
        self.run_request(self.command_builder().debug_broadcast(command))

    def clear_output(self) -> None:
        self.output.clear_output()

    def start_logcat(self) -> None:
        if self.logcat_worker:
            return
        filters = self.config.data.get("logcat_filters", [])
        builder = self.command_builder()
        command = builder.logcat()
        self.log_capture.start(command, builder.serial, filters)
        self.logcat_worker = LogcatWorker(command, filters)
        self.logcat_worker.line_received.connect(self.on_logcat_line)
        self.logcat_worker.stopped.connect(self.on_logcat_stopped)
        self.logcat_worker.start()
        self.start_logcat_button.setEnabled(False)
        self.stop_logcat_button.setEnabled(True)
        self.export_log_button.setEnabled(False)
        filter_text = ", ".join(filters) if filters else "<none>"
        self.append_output(
            "logcat started",
            f"command: {' '.join(command)}\nfilters: {filter_text}",
        )

    def stop_logcat(self) -> None:
        if self.logcat_worker:
            self.logcat_worker.stop()
            self.stop_logcat_button.setEnabled(False)
            self.append_output("logcat stopping", "正在终止 PC 侧 adb logcat 进程")

    def on_logcat_line(self, line: str) -> None:
        self.log_capture.append(line)
        self.output.appendPlainText(line)
        self.export_log_button.setEnabled(self.log_capture.has_log_lines())

    def on_logcat_stopped(self) -> None:
        self.logcat_worker = None
        self.start_logcat_button.setEnabled(True)
        self.stop_logcat_button.setEnabled(False)
        self.export_log_button.setEnabled(self.log_capture.has_log_lines())
        self.append_output(
            "logcat stopped",
            f"已采集 {self.log_capture.line_count} 行；设备 logcat 缓冲区未被清空",
        )

    def export_log(self) -> None:
        if not self.log_capture.has_log_lines():
            QMessageBox.warning(self, "没有日志", "请先启动 logcat 并等待日志输出")
            return
        configured_dir = self.config.data.get("last_log_export_dir", "")
        documents_dir = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.DocumentsLocation
        )
        export_dir = Path(configured_dir or documents_dir or str(self.root))
        default_path = export_dir / default_log_filename(self.serial())
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "导出 logcat 日志",
            str(default_path),
            "Log files (*.log);;Text files (*.txt);;All files (*.*)",
        )
        if not file_path:
            return
        destination = Path(file_path)
        try:
            size = self.log_capture.export_to(destination)
        except OSError as exc:
            QMessageBox.critical(self, "导出失败", str(exc))
            return
        data = dict(self.config.data)
        data["last_log_export_dir"] = str(destination.parent)
        self.config.save(data)
        self.append_output(
            "log exported",
            f"path: {destination}\nlines: {self.log_capture.line_count}\nbytes: {size}",
        )
        QMessageBox.information(self, "导出完成", f"日志已保存到：\n{destination}")

    def reboot_device(self) -> None:
        if self.device_worker:
            QMessageBox.information(self, "操作进行中", "请等待当前设备操作完成")
            return
        answer = QMessageBox.question(
            self,
            "确认重启车机",
            "该操作将执行 adb reboot，车机和当前投屏会暂时中断。是否继续？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.stop_logcat()
        timeout = float(self.config.data.get("device_reboot_timeout_seconds", 300))
        self.start_device_workflow(DeviceWorkflowWorker.REBOOT_DEVICE, timeout)

    def force_restart_app(self) -> None:
        if self.device_worker:
            QMessageBox.information(self, "操作进行中", "请等待当前设备操作完成")
            return
        answer = QMessageBox.question(
            self,
            "确认强制重启应用",
            "该操作会中断当前投屏会话并重新启动 PatacDisplayMirrorService。是否继续？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        timeout = float(self.config.data.get("app_start_timeout_seconds", 60))
        self.start_device_workflow(DeviceWorkflowWorker.RESTART_APP, timeout)

    def push_apk(self) -> None:
        if self.device_worker:
            QMessageBox.information(self, "操作进行中", "请等待当前设备操作完成")
            return
        if not self.serial():
            QMessageBox.warning(self, "缺少设备", "请先选择或输入设备 serial")
            return
        local_apk = Path(self.apk_path.text().strip())
        if not local_apk.is_file():
            QMessageBox.warning(self, "APK 不存在", f"找不到本地 APK：\n{local_apk}")
            return
        if local_apk.suffix.lower() != ".apk":
            QMessageBox.warning(self, "文件类型错误", "请选择有效的 APK 文件")
            return
        answer = QMessageBox.question(
            self,
            "确认 push APK",
            "该操作将依次执行 adb root、adb remount、adb push、sync 和 ls。\n"
            "不会备份旧 APK，也不会自动重启车机。\n\n"
            f"设备：{self.serial()}\n"
            f"构建 APK：{local_apk}\n"
            "push 文件名：SGMDisplayMirror.apk\n"
            "目标目录：/system/app/SGMDisplayMirror/\n\n是否继续？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.stop_logcat()
        self.save_config()
        timeout = float(self.config.data.get("apk_push_timeout_seconds", 180))
        self.start_device_workflow(
            DeviceWorkflowWorker.PUSH_APK,
            timeout,
            local_apk,
        )

    def start_device_workflow(
        self,
        operation: str,
        timeout: float,
        local_apk: Path | None = None,
        backup_dir: Path | None = None,
    ) -> None:
        builder = self.command_builder()
        poll_interval = float(
            self.config.data.get("device_poll_interval_seconds", 2)
        )
        controller = AdbDeviceController(
            builder,
            self.on_device_workflow_progress,
            poll_interval,
            discover_aapt2(self.aapt2_path.text().strip(), (self.root,)),
        )
        worker = DeviceWorkflowWorker(
            operation,
            controller,
            timeout,
            local_apk,
            backup_dir,
        )
        controller.progress = worker.progress.emit
        worker.progress.connect(self.on_device_workflow_progress)
        worker.completed.connect(self.on_device_workflow_completed)
        worker.finished.connect(self.on_device_workflow_finished)
        self.device_worker = worker
        self.set_device_actions_enabled(False)
        titles = {
            worker.REBOOT_DEVICE: "重启车机",
            worker.RESTART_APP: "强制重启应用",
            worker.PUSH_APK: "push APK",
            worker.ANALYZE_APK: "分析 APK",
        }
        title = titles.get(operation, operation)
        self.append_output(title, f"serial={builder.serial}, timeout={timeout:.0f}s")
        worker.start()

    def on_device_workflow_progress(self, message: str) -> None:
        self.append_output("device workflow", message)

    def on_device_workflow_completed(
        self,
        operation: str,
        success: bool,
        message: str,
    ) -> None:
        if operation == DeviceWorkflowWorker.PUSH_APK:
            title = "APK push 成功" if success else "APK push 失败"
        elif operation == DeviceWorkflowWorker.ANALYZE_APK:
            title = "APK 分析结果" if success else "APK 分析失败"
        else:
            title = "程序启动成功" if success else "程序启动失败"
        self.append_output(title, message)
        if operation == DeviceWorkflowWorker.ANALYZE_APK:
            return
        if success:
            QMessageBox.information(self, title, message)
        else:
            QMessageBox.critical(self, title, message)

    def on_device_workflow_finished(self) -> None:
        self.device_worker = None
        self.set_device_actions_enabled(True)

    def set_device_actions_enabled(self, enabled: bool) -> None:
        self.reboot_device_button.setEnabled(enabled)
        self.restart_app_button.setEnabled(enabled)
        self.push_apk_button.setEnabled(enabled)
        self.analyze_apk_button.setEnabled(enabled)

    def append_output(self, title: str, text: str) -> None:
        self.output.append_section(title, text)

    def closeEvent(self, event) -> None:
        if self.logcat_worker:
            self.logcat_worker.stop()
            self.logcat_worker.wait(1000)
        if self.device_worker:
            self.device_worker.stop()
            self.device_worker.wait(12000)
        self.log_capture.close(delete=True)
        super().closeEvent(event)


    # --- 3. 在 MainWindow 类中增加 search_output 方法 ---
    def search_output(self) -> None:
        text, ok = QInputDialog.getText(self, "搜索输出", "请输入要搜索的内容：")
        if ok:
            # 无论 text 是否为空都调用，以支持清空搜索词时取消高亮
            self.output.search_and_highlight(text)
