# CanTestRunner

CanTestRunner 是一个运行在 Windows 上的通用 YAML 场景测试工具，支持通过桌面 GUI 或 CLI 执行 Android/车机设备的 ADB、logcat、广播、ContentProvider、时序控制、日志断言和证据报告，同时保留后续接入 Bridge App、串口、CANoe、HTTP 等能力的 Adapter 扩展边界。

当前版本：`0.2.0`

日常使用请直接双击 `CanTestRunner.exe` 打开图形工作台；`ScenarioRunner.exe` 保留给命令行、批处理和 CI 使用。

## 1. 当前能力

- 命令：`run`、`validate`、`list`、`doctor`
- DSL：`variables`、`profiles`、`adapters`、`setup`、`steps`、`assertions`、`teardown`
- Action：`adb`、`send`、`query`、`wait`、`repeat`、`assert_log`、`assert_order`、`collect_artifacts`
- Adapter：`adb_shell`、`adb_logcat`、`android_broadcast`、`android_content`
- 变量：`${variables.xxx}`、`${profile.xxx}`、`${runtime.xxx}`、`${env.xxx}`
- 随机参数：固定 `random_seed` 后可复现
- 报告：`result.json`、`result.html`、`runner.log`、`device.logcat` 和 `artifacts/`
- GUI：场景筛选、Profile 选择、变量编辑、Dry-run、校验、设备诊断、运行、停止和实时输出
- 快捷操作：清除/复制输出、打开最新 HTML 报告、日志目录、场景目录和报告目录

当前暂不包含 Bridge App、并行分支和 CANoe/串口适配器。

## 2. 目录结构

```text
CanTestRunner/
  code/scenario_runner/       Runner 源码
  code/scenario_runner/gui/   PySide6 GUI 源码
  config/                     外部配置示例
  scenarios/                  可直接修改的 YAML 场景
  tests/                      单元测试
  doc/                        规划与设计文档
  reports/                    默认运行报告目录
  requirements.txt
  pyproject.toml
  build_exe.ps1
```

YAML、配置和报告都放在 EXE 外部。修改测试参数或新增场景不需要重新打包 EXE。

## 3. 开发环境启动

在项目根目录执行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install -e .
```

验证所有场景：

```powershell
.\.venv\Scripts\python.exe -m scenario_runner list --scenarios scenarios
.\.venv\Scripts\python.exe -m scenario_runner validate `
  --scenario scenarios\examples\dry_run_smoke.yaml `
  --profile default
```

不连接设备执行离线冒烟：

```powershell
.\.venv\Scripts\python.exe -m scenario_runner run `
  --scenario scenarios\examples\dry_run_smoke.yaml `
  --profile default `
  --dry-run
```

开发环境启动 GUI：

```powershell
.\.venv\Scripts\python.exe -m scenario_runner.gui_main
```

## 4. 双击启动与问题日志

`CanTestRunner.exe` 是无控制台窗口的桌面工作台，双击后直接进入 GUI。`ScenarioRunner.exe` 是命令行工具，无参数双击时会显示帮助并等待用户按 Enter。

启动与异常日志默认位于 EXE 同级目录：

```text
logs\ScenarioRunner.log
logs\ScenarioRunnerGUI.log
```

日志采用 2 MB 自动轮转，最多保留 5 个历史文件，记录以下信息：

- Runner 版本、EXE 路径、当前工作目录和启动参数
- 实际执行的命令及退出码
- 场景名称、PASS/FAIL、报告目录和失败原因
- 未预期异常的 Python 堆栈

如果 EXE 所在目录不可写，日志会回退到：

```text
%LOCALAPPDATA%\CanTestRunner\logs\ScenarioRunner.log
```

排查问题时应同时提供 `ScenarioRunnerGUI.log`、`ScenarioRunner.log` 和对应 `reports\<运行目录>\runner.log`。

## 5. 连接车机执行

先检查 ADB 和设备：

```powershell
.\.venv\Scripts\python.exe -m scenario_runner doctor `
  --scenario scenarios\android\app_switch_hides_overlay.yaml `
  --profile bench_557
```

执行应用切换场景：

```powershell
.\.venv\Scripts\python.exe -m scenario_runner run `
  --scenario scenarios\android\app_switch_hides_overlay.yaml `
  --profile bench_557
```

临时覆盖 YAML 变量：

```powershell
.\.venv\Scripts\python.exe -m scenario_runner run `
  --scenario scenarios\fsa\immersive_restmode_arbitration.yaml `
  --profile bench_557 `
  --set repeat_count=100 `
  --set mirror_exit_delay_ms=20
```

当电脑连接多台设备时，在场景 profile 中配置明确的 `device` 序列号，或通过 profile 的 `overrides` 覆盖 Adapter 配置。

## 6. YAML 基本格式

```yaml
version: 1
name: sample

profiles:
  default:
    adb: adb
    device: auto

variables:
  delay_ms: 100

adapters:
  android:
    type: adb_shell
  logcat:
    type: adb_logcat
    clear: true
    filters: ["MyTag:D", "*:S"]

setup:
  - action: adb
    adapter: android
    command: [logcat, -c]

steps:
  - action: adb
    adapter: android
    command: [shell, am, start, -n, com.example/.MainActivity]
  - action: wait
    ms: ${variables.delay_ms}

assertions:
  - action: assert_log
    adapter: logcat
    contains: ["expected text"]
    not_contains: ["unexpected text"]
    timeout_ms: 3000
  - action: assert_order
    adapter: logcat
    order: ["request", "result=APPLIED"]

teardown:
  - action: collect_artifacts
    adapter: android
```

ADB 命令推荐使用 YAML 数组，Windows 路径、JSON 和带空格参数不会发生二次命令行解析：

```yaml
command: [pull, /data/local/tmp/result.json, "C:\\Temp\\result.json"]
```

## 7. 广播与 ContentProvider

广播 Adapter 会根据值类型自动选择 `--ez`、`--ei`、`--ef` 或 `--es`：

```yaml
adapters:
  bridge:
    type: android_broadcast

steps:
  - action: send
    adapter: bridge
    params:
      action: com.patac.testbridge.ACTION
      extras:
        displayId: 0
        enabled: true
      payload:
        domain: fsa
        action: set_screen_off
```

ContentProvider 查询示例：

```yaml
adapters:
  provider:
    type: android_content

steps:
  - action: query
    adapter: provider
    params:
      uri: content://com.example.provider/state
      projection: [displayId, state]
```

## 8. 报告与退出码

每次运行会在 `reports/<时间_场景名>/` 下生成独立证据目录。

| 退出码 | 含义 |
|---|---|
| `0` | 场景通过，或 validate/list/doctor 检查通过 |
| `1` | 场景断言失败，或 doctor/list 检查未通过 |
| `2` | YAML、变量、Adapter 或参数错误 |
| `130` | 用户中断 |

`result.json` 适合后续 CI/平台接入，`result.html` 适合测试人员直接查看。

## 9. 运行测试

```powershell
$env:PYTHONPATH = "$PWD\code"
python -m unittest discover -s tests -v
```

## 10. 打包 Windows EXE

```powershell
powershell -ExecutionPolicy Bypass -File .\build_exe.ps1
```

脚本会直接在 `release/` 下生成交付文件，不再创建时间戳子目录。打包前会先删除 `release/` 中已有的旧交付文件；如果旧 EXE、日志或目录正在被使用，脚本会停止并提示先关闭占用文件后重试。交付目录包含 GUI `CanTestRunner.exe`、CLI `ScenarioRunner.exe`、`scenarios/`、`config/` 和 README。

打包后执行：

```powershell
.\release\ScenarioRunner.exe list --scenarios .\release\scenarios
.\release\CanTestRunner.exe
```

## 11. 当前边界

- `android_broadcast` 只能调用设备当前允许 ADB shell 触发的广播；受签名权限保护的 Framework/vendor API 仍需后续 TestBridge App。
- `assert_log` 依赖可观测日志。量产包日志不足时，应补充状态查询接口，不能只增加模糊字符串断言。
- 当前 `repeat` 是串行执行。竞态测试的并行分支、随机抖动逐轮重采样和 seed replay 将进入下一版。
