# 通用YAML场景Runner长期规划方案

## 1. 定位

本文基于《FSA仪表接口仲裁与YAML场景测试方案.md》继续扩展，但目标不再局限于 SGMDisplayMirror 投屏、沉浸观影、小憩模式，而是规划一套可长期迭代的通用场景测试 runner。

目标形态：

```text
Windows 可执行程序 + YAML 场景脚本 + 可插拔 Adapter + 可选车机 Bridge App + 统一报告
```

它应当支持以下类型的测试：

1. Android/车机应用场景：投屏、沉浸观影、浮窗、应用切换、多屏互动。
2. Framework/系统服务场景：FSA、Settings、ContentProvider、Binder 服务、Window/Display 状态。
3. 车控/座舱场景：档位、电源、车速、门锁、空调、座椅、灯光、休憩模式。
4. 竞态/时序场景：多信号并发、延迟、旧事件晚到、重复发送、后写覆盖。
5. 回归验证场景：固定脚本、批量执行、日志断言、报告归档。

## 2. 总体设计原则

| 原则 | 说明 |
|---|---|
| 通用优先 | runner 不写死投屏、FSA 或某个包名，只理解动作、变量、断言和 adapter |
| Windows 友好 | 测试人员可以直接运行 exe，不强依赖开发环境 |
| 脚本可调 | YAML 中暴露 delay、repeat、displayId、signal value 等参数 |
| Adapter 插拔 | ADB、logcat、HTTP、ContentProvider、Bridge App、串口/CAN 工具都作为 adapter |
| 可观测 | 每个步骤有 requestId、开始时间、结束时间、命令、结果、关键日志 |
| 可复现 | 支持 random seed、固定时序、失败证据打包 |
| 可扩展 | 后续新增车控、音频、显示、诊断场景，只新增 adapter 或 YAML，不改 runner 核心 |
| 可产品化 | 能从命令行工具逐步演进到 GUI、CI、测试平台接入 |

## 3. 推荐技术路线

### 3.1 Windows Runner 推荐使用 Python

推荐第一阶段使用 Python 实现 runner，再通过 PyInstaller 打包成 Windows exe。

原因：

1. YAML、ADB、logcat、正则、报告生成等生态成熟。
2. 测试脚本开发成本低，适合快速迭代。
3. 后续可以打包成单文件 exe，测试人员不需要手动安装 Python。
4. 插件机制容易实现，adapter 可以按 Python 模块动态加载。

技术选型建议：

| 模块 | 推荐 |
|---|---|
| CLI | `argparse` 或 `typer` |
| YAML | `PyYAML` |
| 模板变量 | 简化版 `${variables.xxx}`，后续可扩展 Jinja2 |
| 进程执行 | `subprocess` |
| 日志流 | `threading` + `queue` |
| 报告 | JSON + HTML + JUnit XML |
| 打包 | PyInstaller |
| GUI 后续扩展 | PySide6 / Qt / Web UI 均可，第一阶段不建议先做 GUI |

### 3.2 其他技术对比

| 技术 | 优点 | 风险 | 结论 |
|---|---|---|---|
| Python + PyInstaller | 上手快、生态成熟、适合测试工具 | exe 体积较大，依赖打包要管理 | 推荐第一阶段 |
| Go | 单文件天然好发版，并发模型好 | YAML/ADB/报告生态需要自己封装更多 | 适合 runner 稳定后重写核心 |
| Node.js | 前端/GUI 生态好 | Windows 分发和 adb 流式日志不如 Python 直接 | 可作为 GUI 层 |
| Rust | 性能和可靠性好 | 开发成本高 | 不适合第一阶段 |

建议结论：先用 Python 形成可用工具和脚本资产，等 schema 与 adapter 稳定后，再评估是否用 Go/Rust 重写核心执行器。

## 4. 总体架构

```mermaid
flowchart LR
    A["YAML Scenario"] --> B["Scenario Parser"]
    B --> C["Variable Resolver"]
    C --> D["Execution Engine"]
    D --> E["Adapter Manager"]
    E --> F["ADB Adapter"]
    E --> G["Logcat Adapter"]
    E --> H["Bridge App Adapter"]
    E --> I["HTTP/Socket Adapter"]
    E --> J["Vehicle/CAN Adapter"]
    D --> K["Assertion Engine"]
    K --> L["Report Engine"]
    L --> M["JSON/HTML/JUnit/Artifacts"]
```

核心模块说明：

| 模块 | 职责 |
|---|---|
| Scenario Parser | 读取 YAML，校验 schema，展开 include/profile |
| Variable Resolver | 解析 `${variables.xxx}`、环境变量、运行时变量 |
| Execution Engine | 按步骤执行，支持 wait/repeat/parallel/cleanup |
| Adapter Manager | 根据 adapter 类型加载具体实现 |
| Assertion Engine | 处理 log/state/screenshot/file 等断言 |
| Artifact Collector | 收集 logcat、截图、dumpsys、执行记录 |
| Report Engine | 输出人可读和 CI 可读报告 |

## 5. YAML DSL 规划

### 5.1 顶层结构

```yaml
version: 1
name: generic_vehicle_scenario
description: 通用车机/车控场景

profiles:
  default:
    device: auto
    adb: adb
  bench_557:
    device: 0123456789
    product: 557

variables:
  display_id: 0
  repeat_count: 10
  delay_ms: 100

adapters:
  android:
    type: adb_shell
  logcat:
    type: adb_logcat
  fsa:
    type: bridge_app

setup:
  - action: adb
    command: logcat -c

steps:
  - name: send_signal
    action: send
    adapter: fsa
    params:
      signal: SCREEN_OFF
      value: true
      displayId: ${variables.display_id}

assertions:
  - action: assert_log
    adapter: logcat
    contains:
      - "FsaArbiter decision"

teardown:
  - action: collect_artifacts
```

### 5.2 action 能力

| action | 说明 | 使用场景 |
|---|---|---|
| `adb` | 执行原始 adb 命令 | 临时命令、dumpsys、am、pm |
| `send` | 通过 adapter 发送抽象信号 | FSA、车控、应用广播 |
| `query` | 查询状态 | settings、content provider、dumpsys、bridge state |
| `wait` | 等待指定时间 | 时序控制 |
| `repeat` | 循环执行子步骤 | 稳定性测试 |
| `parallel` | 并行执行子步骤 | 竞态/抢写测试 |
| `assert_log` | 断言日志 | 验证链路是否执行 |
| `assert_state` | 断言状态 | 验证最终状态 |
| `assert_order` | 断言事件先后顺序 | 验证仲裁时序 |
| `screenshot` | 截图 | UI 结果留证 |
| `collect_artifacts` | 收集证据 | 失败分析 |

### 5.3 断言能力

断言不应只支持“包含字符串”，长期需要覆盖：

| 断言 | 示例 |
|---|---|
| contains | 日志包含 `result=APPLIED` |
| not_contains | 指定时间内不应出现 `result=APPLIED owner=Mirror` |
| regex | 正则匹配 `requestId=\w+` |
| order | `RestMode request` 必须早于 `Mirror suppressed` |
| eventually | 3 秒内最终状态变成 `REST_MODE_ON` |
| stable_for | 状态连续 2 秒不变化 |
| count | 100 轮内失败次数为 0 |
| numeric_compare | 温度、电压、车速等数值断言 |

## 6. Adapter 体系

### 6.1 Adapter 抽象接口

runner 核心只调用统一接口，不感知具体技术。

```text
Adapter.open(context)
Adapter.send(action, params)
Adapter.query(params)
Adapter.assert(expectation)
Adapter.close()
```

### 6.2 第一阶段必须支持的 Adapter

| Adapter | 能力 | 备注 |
|---|---|---|
| `adb_shell` | 执行 adb shell 命令 | 最基础能力 |
| `adb_logcat` | 启动/停止/过滤/搜索 logcat | 必须支持流式采集 |
| `adb_file` | pull/push 文件 | 收集证据、部署配置 |
| `android_broadcast` | `adb shell am broadcast` | 调 debug bridge 或已有广播 |
| `android_content` | `adb shell content query/update` | 适配 ContentProvider |
| `android_settings` | `settings get/put` | 适配 Settings 场景 |

### 6.3 第二阶段扩展 Adapter

| Adapter | 价值 |
|---|---|
| `bridge_app` | 调受权限保护的 Framework/vendor Java API |
| `uiautomator` | 覆盖真实 UI 点击链路 |
| `http` | 调设备端 HTTP debug 服务或台架服务 |
| `socket` | 低延迟控制设备端测试服务 |
| `serial` | 控制串口台架 |
| `canoe/canalyzer` | 对接 Vector 工具或车控仿真 |
| `mqtt` | 对接实验室消息总线 |

## 7. Windows EXE 程序形态

### 7.1 推荐交付目录

```text
scenario-runner/
  ScenarioRunner.exe
  config/
    runner.yaml
    device_profiles.yaml
  scenarios/
    fsa/
    vehicle/
    display/
    audio/
  adapters/
    custom/
  reports/
  logs/
  tools/
    adb.exe
```

注意：`config`、`scenarios`、`adapters/custom` 必须放在 exe 外部。这样修改 YAML、设备配置、ADB 指令时不需要重新打包 exe。

### 7.2 CLI 命令设计

```powershell
ScenarioRunner.exe run --scenario scenarios\fsa\immersive_restmode_race.yaml --profile bench_557
ScenarioRunner.exe list --scenarios scenarios
ScenarioRunner.exe validate --scenario scenarios\fsa\immersive_restmode_race.yaml
ScenarioRunner.exe doctor --profile bench_557
ScenarioRunner.exe replay --report reports\20260718_001\result.json
```

命令说明：

| 命令 | 作用 |
|---|---|
| `run` | 执行场景 |
| `list` | 列出场景 |
| `validate` | 校验 YAML 语法和 schema |
| `doctor` | 检查 adb、设备连接、权限、Bridge App 是否可用 |
| `replay` | 根据报告复盘步骤、日志、失败点 |

### 7.3 报告输出

每次执行生成独立目录：

```text
reports/
  20260718_153000_immersive_restmode_race/
    result.json
    result.html
    junit.xml
    runner.log
    device.logcat
    artifacts/
      dumpsys_window.txt
      dumpsys_activity.txt
      screenshot_001.png
```

报告必须回答四个问题：

1. 执行了什么场景。
2. 每一步何时执行、命令是什么、结果是什么。
3. 断言为什么通过或失败。
4. 失败时能直接看到关键日志和证据文件。

## 8. Bridge App 规划

### 8.1 是否必须做 Bridge App

Bridge App 不是第一优先级。判断标准如下：

| 条件 | 是否需要 Bridge |
|---|---|
| 已有 `adb shell cmd` 可以触发目标接口 | 不需要 |
| 已有 debug broadcast/content provider | 不需要 |
| 目标接口必须 platform 签名/system 权限 | 需要 |
| 目标接口只能在 Android Java 进程中通过 vendor/framework API 调用 | 需要 |
| 需要接收系统回调并转成可断言状态 | 建议需要 |
| 只是做 UI 点击验证 | 不一定，需要 UI 自动化即可 |

### 8.2 Bridge App 正确定位

Bridge App 应是测试桥，不是业务 App，也不是把 framework jar 硬塞进 APK 的壳子。

正确做法：

1. Framework/vendor jar 作为 `compileOnly` 或系统编译依赖。
2. APK 通过 platform 签名或安装到 `system/priv-app` 获取必要权限。
3. 对外只暴露稳定测试接口，例如 broadcast、service、content provider、本地 socket。
4. 所有接口 debug-only，量产包默认不内置或默认关闭。
5. 每次调用必须打印标准化日志，方便 runner 断言。

### 8.3 Bridge App 推荐协议

优先使用 JSON 描述请求，避免每次新增信号都改 broadcast 参数。

```json
{
  "requestId": "20260718-001",
  "domain": "fsa",
  "action": "set_screen_off",
  "owner": "RestMode",
  "displayId": 0,
  "value": true,
  "timestampMs": 1780000000000,
  "extras": {
    "reason": "test_race"
  }
}
```

ADB 触发示例：

```powershell
adb shell am broadcast ^
  -a com.patac.testbridge.ACTION ^
  --es payload "{ \"domain\":\"fsa\", \"action\":\"set_screen_off\", \"value\":true }"
```

Bridge App 返回/日志建议：

```text
TestBridge requestId=20260718-001 domain=fsa action=set_screen_off result=ACCEPTED
FsaArbiter decision requestId=20260718-001 owner=RestMode result=APPLIED
```

## 9. 时序与竞态能力设计

本 runner 的长期价值不只是发命令，而是可控地制造时序。

### 9.1 并发步骤

```yaml
steps:
  - name: race_restmode_and_mirror_exit
    action: parallel
    join: all
    branches:
      - name: restmode_on
        steps:
          - action: wait
            ms: 0
          - action: send
            adapter: fsa
            params:
              owner: RestMode
              signal: REST_MODE
              value: true
      - name: mirror_exit
        steps:
          - action: wait
            ms: ${variables.mirror_delay_ms}
          - action: send
            adapter: fsa
            params:
              owner: Mirror
              signal: SCREEN_OFF
              value: false
```

### 9.2 抖动与随机

```yaml
variables:
  repeat_count: 100
  random_seed: 20260718
  mirror_delay_ms:
    random:
      min: 0
      max: 500
```

要求：

1. 每次随机必须记录 seed。
2. 失败报告中必须记录本轮实际 delay。
3. 支持用同一个 seed 重放失败。

## 10. 跨项目通用场景示例

### 10.1 FSA 仲裁场景

```yaml
name: fsa_restmode_vs_immersive
variables:
  display_id: 0
  restmode_delay_ms: 100
steps:
  - action: send
    adapter: fsa
    params:
      owner: Mirror
      signal: SCREEN_OFF
      value: true
      displayId: ${variables.display_id}
  - action: wait
    ms: ${variables.restmode_delay_ms}
  - action: send
    adapter: fsa
    params:
      owner: RestMode
      signal: REST_MODE
      value: true
  - action: assert_log
    contains:
      - "owner=RestMode"
      - "result=APPLIED"
```

### 10.2 车控抢占场景

```yaml
name: vehicle_reverse_preempts_entertainment
steps:
  - action: send
    adapter: media
    params:
      action: PLAY_VIDEO
  - action: send
    adapter: vehicle
    params:
      signal: GEAR
      value: R
  - action: assert_log
    contains:
      - "VehicleControl"
      - "priority=P0"
      - "preempt"
```

### 10.3 Android 应用切换场景

```yaml
name: app_switch_hides_overlay
steps:
  - action: adb
    command: shell am start -n com.arcvideo.car.iqy.video/com.arcvideo.car.play.acivity.PlayerActivity
  - action: wait
    ms: 1000
  - action: adb
    command: shell am start -n com.tencent.qqlive.audiobox/com.tencent.qqliveaudiobox.videodetail.view.VideoDetailActivity
  - action: assert_log
    contains:
      - "topActivity changed"
      - "hide overlay"
```

## 11. 数据模型规划

长期建议将每次执行抽象成固定数据模型，便于平台化。

```text
Run
  runId
  scenarioName
  profile
  startTime
  endTime
  status
  steps[]
  assertions[]
  artifacts[]

Step
  stepId
  name
  action
  adapter
  params
  startTime
  endTime
  status
  stdout
  stderr

Assertion
  assertionId
  type
  expected
  actual
  status
  evidence
```

这些字段后续可以直接进入数据库、测试平台或看板。

## 12. 长期演进路线

### Phase 0：方案与脚本规范

目标：

1. 固化 YAML schema。
2. 固化 adapter 接口。
3. 固化报告格式。
4. 选 2 到 3 个真实场景做样例：FSA 仲裁、应用切换、车控抢占。

产物：

```text
docs/schema.md
scenarios/examples/*.yaml
```

### Phase 1：CLI Runner MVP

目标：

1. 支持 `run/validate/doctor`。
2. 支持 ADB、logcat、broadcast、content provider。
3. 支持 wait/repeat/assert_log/assert_order。
4. 能打包成 Windows exe。

验收：

```text
测试人员无需 Python 环境，双击或命令行运行 ScenarioRunner.exe 即可执行 YAML。
```

### Phase 2：Bridge App

触发条件：

1. 现有 ADB 能力无法触发受保护的系统接口。
2. FSA/车控/vendor API 必须通过系统权限调用。
3. 需要接收系统回调并提供查询接口。

目标：

1. 实现 debug-only TestBridge。
2. 支持 broadcast/service/content provider 至少一种入口。
3. 支持 JSON payload。
4. 支持状态查询和标准日志。

### Phase 3：稳定性与报告增强

目标：

1. 支持 100/1000 轮压力测试。
2. 支持随机时序和 seed 重放。
3. 支持 HTML 报告、JUnit XML、失败证据包。
4. 支持 CI 执行。

### Phase 4：平台化和插件生态

目标：

1. Adapter 插件化。
2. 接入测试管理平台。
3. 支持图形化选择场景、参数和设备 profile。
4. 支持跨项目复用脚本库。

## 13. 风险与约束

| 风险 | 说明 | 应对 |
|---|---|---|
| 设备权限不足 | 受保护 API 无法通过普通 adb 调用 | 增加 debug-only Bridge App |
| YAML 失控复杂 | 过度表达会变成另一门编程语言 | 控制 action 集合，复杂逻辑放 adapter |
| 日志不稳定 | release 版本日志少，断言易失败 | 支持 state query 和标准化仲裁日志 |
| exe 资源内置 | YAML 修改后需要重新打包 | config/scenarios 放 exe 外部 |
| 多设备时间不一致 | 竞态分析依赖时间戳 | runner 统一记录本机时间，设备日志做相对时间分析 |
| Bridge App 安全 | debug 接口可能误入量产 | debug flavor、编译开关、签名和白名单控制 |

## 14. 推荐最小可行实现

第一版建议只做这些能力：

1. `ScenarioRunner.exe run/validate/doctor`
2. YAML 支持 `variables/adapters/setup/steps/teardown`
3. action 支持 `adb/send/wait/repeat/assert_log/assert_order/collect_artifacts`
4. adapter 支持 `adb_shell/adb_logcat/android_broadcast/android_content`
5. 报告支持 `result.json/result.html/device.logcat`
6. 场景样例支持：
   - FSA 沉浸与小憩仲裁
   - 车控抢占娱乐
   - 应用切换隐藏浮窗

暂不建议第一版做：

1. 完整 GUI。
2. 大而全的 Bridge App。
3. 复杂脚本语言能力。
4. 多台架深度集成。

## 15. 结论

长期看，这套工具不应被定义成“投屏测试脚本”，而应定义成“车机状态/信号/时序场景 runner”。

推荐主线是：

```text
Python CLI Runner -> Windows EXE -> Adapter 插件化 -> 可选 TestBridge App -> 报告与 CI -> 平台化
```

Bridge App 是增强能力，不是基础前提。只要目标信号能通过 ADB、ContentProvider、Settings、broadcast 或已有 debug 入口触发，就优先采用纯 Windows runner。只有在受系统权限保护、必须调用 Framework/vendor Java API、或必须接收系统回调时，才规划最小 TestBridge。

这条路线可以同时满足当前 FSA 仲裁验证，也能扩展到车控、音频、显示、多屏、应用切换、系统服务回归等长期测试场景。
