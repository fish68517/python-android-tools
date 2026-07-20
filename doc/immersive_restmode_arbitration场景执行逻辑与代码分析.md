# immersive_restmode_arbitration 场景执行逻辑与代码分析

本文面向初学者，说明 `immersive_restmode_arbitration.yaml` 是如何被 GUI、CLI、Runner、Adapter 和断言代码执行的。

## 1. 场景文件结构

文件位置：

```text
scenarios/fsa/immersive_restmode_arbitration.yaml
release/scenarios/fsa/immersive_restmode_arbitration.yaml
```

核心结构如下：

| YAML 区域 | 行为 |
|---|---|
| `profiles` | 定义运行环境。`default` 和 `bench_557` 都使用 `adb`，设备为 `auto`。 |
| `variables` | 定义可调参数：屏幕 ID、重复次数、两个时序延迟、TestBridge 广播 action。 |
| `adapters` | 定义三种能力：`fsa` 发广播、`logcat` 采集日志、`android` 收集 dumpsys。 |
| `steps` | 执行竞态扫描，重复发送 Mirror/RestMode/Mirror 三类请求。 |
| `assertions` | 检查 RestMode 是否最终 APPLIED，且 Mirror 退出不应在 RestMode 之后错误 APPLIED。 |
| `teardown` | 收集 `activity_state.txt` 和 `display_state.txt` 证据。 |

## 2. GUI 如何启动这个场景

GUI 的入口在 `code/scenario_runner/gui/main_window.py`。

点击 `运行场景` 后，`MainWindow._start_command()` 会拼命令：

```text
ScenarioRunner.exe run --scenario <yaml> --profile <profile> --reports <app_dir>/reports
```

如果勾选了 `Dry-run：不向设备发送 ADB`，GUI 会追加：

```text
--dry-run
```

对应代码逻辑：

```python
if command == "run":
    args.extend(["--reports", str(self.app_dir / "reports")])
    if self.dry_run_checkbox.isChecked():
        args.append("--dry-run")
```

所以勾选和不勾选 Dry-run，进入 CLI 的参数不同，后续执行行为也不同。

## 3. CLI 如何把命令交给 Runner

CLI 入口在 `code/scenario_runner/cli.py`。

`run` 命令中：

1. `_load_with_profile()` 读取 YAML 并应用 profile。
2. 创建 `ScenarioEngine(...)`。
3. 把 `args.dry_run` 传入 engine。
4. 调用 `engine.run()`。
5. 根据 `result.status` 返回退出码：PASS 返回 0，FAIL 返回 1。

关键代码路径：

```text
cli._run()
-> ScenarioEngine(...)
-> ScenarioEngine.run()
```

`validate` 命令不执行设备动作，它只做：

```text
读取 YAML -> 应用 profile -> 解析 variables -> 解析 adapters/setup/steps/assertions/teardown
```

所以 `validate` 成功只说明场景结构、变量、profile、adapter 引用合法，不说明真实车机业务会通过。

## 4. Runner 的总体执行顺序

核心代码在 `code/scenario_runner/engine.py`。

`ScenarioEngine.run()` 的顺序是固定的：

```text
adapters.open_all()
execute setup
execute steps
execute assertions
finally execute teardown
adapters.close_all()
write result.json/result.html
```

这个场景没有 `setup`，所以实际顺序是：

```text
打开 logcat 等 adapter
执行 steps.race_scan
执行 assertions.rest_mode_keeps_priority
执行 assertions.arbitration_order
执行 teardown.collect_artifacts
关闭 adapter
生成报告
```

注意：即使 assertions 失败，`finally` 里的 teardown 仍会执行，所以失败报告中仍然有 `activity_state.txt`、`display_state.txt`。

## 5. Adapter 如何映射到真实能力

adapter 类型注册在 `code/scenario_runner/adapters/manager.py`：

```python
ADAPTER_CLASSES = {
    "adb_shell": AdbAdapter,
    "adb_logcat": LogcatAdapter,
    "android_broadcast": AndroidBroadcastAdapter,
    "android_content": AndroidContentAdapter,
}
```

本场景的映射是：

| YAML adapter | type | Python 类 | 用途 |
|---|---|---|---|
| `fsa` | `android_broadcast` | `AndroidBroadcastAdapter` | 执行 `adb shell am broadcast`，发送 TestBridge payload。 |
| `logcat` | `adb_logcat` | `LogcatAdapter` | 启动 `adb logcat`，把目标日志写入 `device.logcat` 并供断言读取。 |
| `android` | `adb_shell` | `AdbAdapter` | 执行 dumpsys，收集失败证据。 |

## 6. race_scan 每一轮做什么

`race_scan` 是一个 `repeat` 动作：

```yaml
count: ${variables.repeat_count}
```

当前变量解析后是：

```text
repeat_count = 10
```

因此它重复 10 轮。每一轮有 5 个动作：

### 6.1 Mirror 请求 screen_off=true

YAML：

```yaml
name: immersive_screen_off_on
action: send
adapter: fsa
payload:
  domain: fsa
  action: set_screen_off
  owner: Mirror
  displayId: 0
  value: true
```

代码执行：

```text
ScenarioEngine._perform_action(action=send)
-> AdapterManager.get("fsa")
-> AndroidBroadcastAdapter.send(params)
-> adb shell am broadcast -a com.patac.testbridge.ACTION --es payload <json>
```

业务含义：模拟沉浸/投屏侧请求关闭屏幕或进入沉浸相关状态。

### 6.2 等待 RestMode 介入窗口

YAML：

```yaml
action: wait
ms: 100
```

代码执行：

```text
ScenarioEngine._perform_action(action=wait)
-> time.sleep(100 / 1000)
```

业务含义：人为制造 100ms 时序窗口，让 RestMode 在 Mirror 请求之后介入。

### 6.3 RestMode 请求 set_rest_mode=true

YAML：

```yaml
name: rest_mode_on
action: send
adapter: fsa
payload:
  domain: fsa
  action: set_rest_mode
  owner: RestMode
  displayId: 0
  value: true
```

业务含义：模拟小憩模式开启。它应该比后续 Mirror 退出请求有更高优先级。

### 6.4 等待 Mirror 退出窗口

YAML：

```yaml
action: wait
ms: 50
```

业务含义：让 Mirror 退出请求在 RestMode 之后 50ms 到达，用来验证后到低优先级事件是否会覆盖高优先级 RestMode。

### 6.5 Mirror 请求 screen_off=false

YAML：

```yaml
name: mirror_exit_requests_screen_off_false
action: send
adapter: fsa
payload:
  domain: fsa
  action: set_screen_off
  owner: Mirror
  displayId: 0
  value: false
```

业务含义：模拟投屏/沉浸退出时想取消 screen_off。正确仲裁结果应该是：如果 RestMode 已经接管，Mirror 的 `false` 不能破坏 RestMode 状态。

## 7. send 动作如何变成 ADB 广播

`AndroidBroadcastAdapter.send()` 会把 YAML 的 payload 转成 JSON 字符串，并放到 Android 广播 extra：

```text
--es payload {"domain":"fsa","action":"set_rest_mode","owner":"RestMode","displayId":0,"value":true}
```

完整命令形态近似：

```powershell
adb shell am broadcast -a com.patac.testbridge.ACTION --es payload "{...}"
```

所以设备端 TestBridge 必须满足：

1. 能接收 `com.patac.testbridge.ACTION`。
2. 能读取名为 `payload` 的 string extra。
3. 能解析 JSON。
4. 能根据 `domain=fsa` 和 `action=set_rest_mode/set_screen_off` 调用真实 FSA 或测试接口。
5. 能输出 runner 断言需要的日志。

## 8. logcat adapter 如何工作

`LogcatAdapter.open()` 在非 Dry-run 时会：

1. 如果 `clear: true`，先执行 `adb logcat -c` 清理历史日志。
2. 启动一个后台 `adb logcat -v threadtime` 进程。
3. 追加 YAML 中的 filters：

```text
TestBridge:I FsaArbiter:I *:S
```

4. 后台线程持续读取 logcat 输出，保存到内存和 `device.logcat` 文件。

这意味着：只有 tag 为 `TestBridge` 或 `FsaArbiter`，且等级为 INFO 以上的日志会进入断言缓冲区。其它 tag 即使设备真的输出了，也会被 `*:S` 过滤掉。

## 9. assertions 如何判断 PASS/FAIL

本场景有两个断言。

### 9.1 rest_mode_keeps_priority

类型：`assert_log`

要求：

```text
必须包含 owner=RestMode
必须包含 result=APPLIED
不能包含 owner=Mirror result=APPLIED value=false afterRestMode=true
最多等待 3000ms
```

代码执行：

```text
ScenarioEngine._assert_log()
-> logcat.text()
-> _evaluate_log_assertion(text, params)
-> 成功则 PASS，超时仍不满足则抛 AssertionFailure
```

本次真实执行失败就是卡在这里：

```text
missing log text: 'owner=RestMode'; missing log text: 'result=APPLIED'
```

### 9.2 arbitration_order

类型：`assert_order`

要求：

```text
owner=RestMode
result=APPLIED
```

按顺序出现。

注意：当前真实执行中第一个断言已经失败，runner 进入异常处理，所以第二个断言没有继续执行；Dry-run 中两个断言都被标记为 SKIPPED。

## 10. Dry-run 和真实运行的代码差异

| 行为 | Dry-run=True | Dry-run=False |
|---|---|---|
| ADB 命令 | 不执行，直接返回 `DRY-RUN` 成功文本 | 调用真实 `adb` |
| wait | 不 sleep | 按 ms 真实等待 |
| logcat | 不启动真实 logcat | 启动 `adb logcat` 后台进程 |
| assert_log | SKIPPED | 真实检查 logcat 文本 |
| assert_order | SKIPPED | 真实检查 logcat 顺序 |
| collect_artifacts | 生成 DRY-RUN 输出 | 执行真实 dumpsys |
| PASS 含义 | 流程语法和调度通过 | 业务断言也必须满足 |

因此：

```text
Dry-run PASS != 真实业务 PASS
```

Dry-run 更像“预演”和“检查脚本结构”，真实运行才是“检查设备行为”。

## 11. 本场景与 SGM FSA 业务链路

历史 SGM 分析中，沉浸观影退出到 FSA 的关键链路是：

```text
PatacTurnOffViewModel.switchTurnOffState()
-> SetTurnOffStateCompleUseCase
-> PatacHudRepository
-> PatacHudManager.setTurnOffState()
-> PatacFsaManager.invokeMethod(..., "setSetScreenOffState", ...)
```

这个 YAML 场景不是直接调用上述 Java/Kotlin 函数，而是通过 TestBridge 广播间接触发类似的 FSA 动作。它的核心价值是：在 Windows 上用可调参数扫描竞态窗口，不需要每次手工点 UI。

最重要的三个变量是：

| 变量 | 当前值 | 用途 |
|---|---:|---|
| `repeat_count` | 10 | 重复次数，越大越容易暴露偶发竞态。 |
| `restmode_on_delay_ms` | 100 | Mirror true 和 RestMode true 之间的间隔。 |
| `mirror_exit_delay_ms` | 50 | RestMode true 和 Mirror false 之间的间隔。 |

如果后续要深入验证，可以围绕这三个变量做矩阵测试。

## 12. 初学者如何读一次报告

建议按这个顺序看：

1. 看 `RUN START` 的 `dry_run` 是 true 还是 false。
2. 看 `variables` 是否符合你本次想测的参数。
3. 看 `repeat` 是否跑够次数。
4. 看每个 `send` 是否只是 ADB 命令成功，还是有业务日志证明处理成功。
5. 看 `device.logcat` 是否有目标 tag。
6. 看第一个 FAIL 的 step，通常它才是根因入口。
7. 看 `result.json` 中失败 step 的 `request/error/evidence`。
8. 看 `artifacts` 里的 dumpsys 文件，确认失败时设备状态。

本次失败报告的第一失败点是 `S0052 rest_mode_keeps_priority`，不是前面的 `send`。
