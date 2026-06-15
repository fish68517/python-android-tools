# SGMDisplayMirror 多屏调试工作台

## 独立仓库说明

工作台可以作为独立 PC 工具仓库放置，不需要位于 SGMDisplayMirror Android 工程内部。
它不会 import、复制或编译 Android 主仓库和 `debug-mirror-provider` 的源码；两者仅通过
ADB、设备包名和广播协议交互。

- Android 工程默认位于 `E:\SGMDisplayMirror`，APK 路径保存在 `config.json`，可在界面中
  选择其他 APK 后保存。
- `Debug dump`、`Debug clear` 使用固定广播 action 和 receiver 名称。发送前工作台会先用
  `dumpsys package` 检查当前车机 APK 是否已集成 receiver；未集成时只输出原因，不发送
  无效广播。
- `debug-mirror-provider` 是否真正可用由 Android APK 的 Gradle 依赖、Manifest 合并和
  `DebugMirrorBootstrap` 注册状态决定，与 PC 工作台所在目录无关。

这是 PC 侧调试工具骨架，用于把 `adb`、`scrcpy`、`logcat`、`dumpsys` 和 debug broadcast 集中到一个 PyQt6 GUI。

## 功能

- 多设备 serial 选择。
- scrcpy 指定 display 和创建 virtual display。
- `dumpsys display/activity/window`。
- `dump topActivity`：按 display 提取当前顶部 Activity。
- `分析 APK`：拉取 `/system/app/SGMDisplayMirror/SGMDisplayMirror.apk`，解析
  `string/three_fingers_drag` 的默认值和 `zh-rCN` 值，同时输出 APK 大小、
  SHA-256 与当前 `pm path`，用于判断 system 包内容及其是否为当前生效版本。
- `ADB 指令`：在输出栏展示 system APK 的 root、remount、备份、删除、push、
  sync、重启和目录检查命令，仅供复制使用，不会自动执行。
- `清除输出`：只清空工作台输出区，不执行 `adb logcat -c`。
- Debug Fake Provider dump/clear。
- 带配置过滤的实时 logcat。
- `导出 log`：自由选择保存目录，将当前过滤后的 logcat 会话保存为 UTF-8 文件。
- 重启车机并等待 ADB、Android 和 SGMDisplayMirror 进程恢复。
- 强制停止并重新启动 `PatacDisplayMirrorService`，验证新进程 PID。
- APK 部署区只保留 `push apk`。默认读取
  `E:\SGMDisplayMirror\presentation\build\outputs\apk\buick\debug\SGMDisplayMirror-buick.apk`。
- 执行 `push apk` 时先在临时目录复制并改名为 `SGMDisplayMirror.apk`，再按
  root、remount、push、sync、ls 五步覆盖
  `/system/app/SGMDisplayMirror/SGMDisplayMirror.apk`；不修改 Gradle 构建产物，不备份、不重启。
- 主界面采用左右结构，左侧为操作区，右侧为输出区，初始宽度比例为 1:3。
- 输出框右侧提供“清除输出”和“查看 ADB 指令”快捷按钮。ADB 指令来自 exe 同目录的
  `adb_commands.txt`，每次点击都会重新读取；可直接编辑该文件增删指令，无需重新打包。
- EXE 无外部配置时使用内置默认值；保存配置时在 EXE 同目录生成 `config.json`。

## 代码结构

```text
main.py                    GUI 启动入口
workbench/
  commands.py              ADB/scrcpy 命令定义
  config.py                配置读写
  constants.py             Android debug 常量
  diagnostics.py           dumpsys 输出解析
  device_control.py        设备重启、应用重启与进程验证
  main_window.py           主窗口和交互编排
  log_capture.py           logcat 临时会话与导出
  widgets.py               可复用 GUI 组件
  workers.py               后台命令和 logcat 线程
tests/
  test_diagnostics.py      命令与 topActivity 解析测试
```

## 安装

```powershell
cd E:\tools\sgm_display_mirror_workbench
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r .\requirements.txt
Copy-Item .\config.example.json .\config.json
```

注意：

- 命令需要在 `E:\tools\sgm_display_mirror_workbench` 根目录执行。
- 不要先 `cd .\.venv\Scripts` 再执行 `pip install -r requirements.txt`，因为
  `requirements.txt` 在工作台根目录，不在 `Scripts` 目录里。

## 启动

```powershell
cd E:\tools\sgm_display_mirror_workbench
.\.venv\Scripts\python.exe main.py
```

## 打包 EXE

```powershell
cd E:\tools\sgm_display_mirror_workbench
.\.venv\Scripts\python.exe -m pip install pyinstaller
.\.venv\Scripts\pyinstaller.exe --noconfirm --clean SGMDisplayMirrorWorkbench.spec
```

如果需要同时生成 `SGMDisplayMirrorWorkbench-updated.exe`：

```powershell
cd E:\tools\sgm_display_mirror_workbench
.\.venv\Scripts\pyinstaller.exe --noconfirm --clean SGMDisplayMirrorWorkbench-updated.spec
```

如果你更习惯单独的打包虚拟环境，也可以这样做：

```powershell
cd E:\tools\sgm_display_mirror_workbench
python -m venv gui_display_mirror
.\gui_display_mirror\Scripts\python.exe -m pip install -r .\requirements.txt
.\gui_display_mirror\Scripts\python.exe -m pip install pyinstaller
.\gui_display_mirror\Scripts\pyinstaller.exe --noconfirm --clean SGMDisplayMirrorWorkbench.spec
```

## 测试

```powershell
cd E:\tools\sgm_display_mirror_workbench
.\gui_display_mirror\Scripts\python.exe -m unittest discover -s tests -v
```

## 常见问题

- `No module named tool_venv`
  这不是当前 README 里的命令，通常是手误把 `venv` 写成了别的模块名，或执行了历史命令。
- `Could not open requirements file`
  这通常是因为当前目录不在工作台根目录。先执行：

```powershell
cd E:\tools\sgm_display_mirror_workbench
```

然后再运行：

```powershell
.\.venv\Scripts\python.exe -m pip install -r .\requirements.txt
```

## 说明

- 第一版不内嵌 scrcpy 窗口，scrcpy 会以独立窗口打开。
- Android debug 命令通过 `adb shell am broadcast` 发送。
- 真实 Surface 镜像仍依赖车机 Framework，工具台不伪造 `SurfaceControl`。
- `清除输出` 仅清空 PC 工具界面；`Debug clear` 清理的是 Android Debug Fake Provider 状态，两者用途不同。
- `启动 logcat` 启动 PC 侧 `adb logcat` 采集；`停止 logcat` 只结束采集进程，不会清空设备日志缓冲区。
- logcat 会话写入临时文件而不是无限堆积在内存中；关闭工作台时删除临时文件。
- `push apk` 接受 `SGMDisplayMirror-buick.apk` 等 APK 文件名，工作台会在临时目录生成
  `SGMDisplayMirror.apk` 后推送，完成后自动清理临时文件。
- `分析 APK` 依赖 Android SDK `build-tools` 中的 `aapt2`。工作台会从配置、
  `ANDROID_SDK_ROOT`、`ANDROID_HOME`、项目 `local.properties` 和默认 SDK 目录
  自动查找，也可以在界面中手动选择 `aapt2.exe`。
- 如果设备提示 remount 失败，需要先确认测试车机允许 `adb root`，必要时人工执行 `adb disable-verity` 并重启后再使用部署功能。
