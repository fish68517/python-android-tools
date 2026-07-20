# immersive_restmode_arbitration 执行失败分析

分析对象：

- 场景文件：`release/scenarios/fsa/immersive_restmode_arbitration.yaml`
- 失败日志：`2026-07-20 15:39:23`，`dry_run=False`
- 成功日志：`2026-07-20 15:42:21`，`dry_run=True`
- 失败报告目录：`release/reports/20260720_153923_719995_immersive_restmode_arbitration`

## 1. 结论

不勾选 `Dry-run：不向设备发送 ADB` 时失败，不是因为 YAML 语法错误，也不是因为 10 轮广播步骤没有执行，而是因为真实执行时最后的日志断言没有等到期望日志：

```text
AssertionFailure: missing log text: 'owner=RestMode'; missing log text: 'result=APPLIED'
```

本次失败报告中的 `device.logcat` 文件大小为 0 字节，说明 runner 启动的 logcat 过滤器没有采集到 `TestBridge` 或 `FsaArbiter` 输出。因此 `rest_mode_keeps_priority` 断言无法证明“小憩模式 RestMode 获得仲裁并被 APPLIED”，场景判定为 FAIL。

勾选 Dry-run 时成功，是因为 Dry-run 是“流程模拟模式”：它不向设备发送 ADB，不真正启动 logcat，不真正等待业务日志；并且代码会跳过 `assert_log` 和 `assert_order`。所以 Dry-run 的 PASS 只说明 YAML 能解析、流程能走完、变量能替换，不说明真实车机业务通过。

## 2. 这个场景想验证什么

场景名称是 `immersive_restmode_arbitration`，描述是：

```text
Exercise the timing between immersive viewing and rest mode through a test bridge.
```

按当前 YAML，它在模拟一个竞态窗口：

1. 沉浸/投屏侧 `Mirror` 先请求 `set_screen_off=true`。
2. 等待 `restmode_on_delay_ms=100ms`。
3. 小憩模式 `RestMode` 请求 `set_rest_mode=true`。
4. 等待 `mirror_exit_delay_ms=50ms`。
5. 投屏退出侧 `Mirror` 又请求 `set_screen_off=false`。
6. 上述流程重复 `repeat_count=10` 次，用来扫描时序竞态。
7. 最后检查日志中必须出现 `owner=RestMode` 和 `result=APPLIED`，且不能出现 `owner=Mirror result=APPLIED value=false afterRestMode=true`。

业务含义是：当小憩模式已经进入或正在进入时，后到的投屏退出请求不应该把小憩模式需要的屏幕关闭状态错误取消。期望的仲裁结果是 RestMode 保持优先级。

## 3. 失败日志逐段解释

### 3.1 真实执行确实跑了 10 轮

失败日志开头为：

```text
RUN START ... scenario=immersive_restmode_arbitration profile=default dry_run=False
STEP START id=S0001 action=repeat name=race_scan
REPEAT location=steps[0] iteration=1/10
```

后续一直执行到：

```text
REPEAT location=steps[0] iteration=10/10
STEP END id=S0001 status=PASS duration_ms=4869
```

这说明 `repeat_count=10` 生效，核心步骤没有在发送广播阶段中断。

### 3.2 广播步骤 PASS 只代表 adb 命令成功返回

真实执行中每个 `send` 步骤都有类似输出：

```text
Broadcast completed: result=0
```

这只说明 Windows 侧通过 `adb shell am broadcast` 把广播命令发出去了，并且 adb/am 命令本身返回成功。它不能直接证明：

- `com.patac.testbridge.ACTION` 一定被目标 TestBridge 接收；
- payload 一定被目标 App 正确解析；
- FSA 仲裁代码一定执行；
- 设备端一定输出了 `TestBridge` / `FsaArbiter` 日志。

所以本次“发送广播 PASS”和“业务断言 FAIL”并不矛盾。

### 3.3 真正失败点是日志断言

失败发生在：

```text
STEP START id=S0052 action=assert_log name=rest_mode_keeps_priority adapter=logcat
STEP END id=S0052 status=FAIL duration_ms=3041
RUN ERROR AssertionFailure: missing log text: 'owner=RestMode'; missing log text: 'result=APPLIED'
```

这对应 YAML 中的断言：

```yaml
contains:
  - "owner=RestMode"
  - "result=APPLIED"
not_contains:
  - "owner=Mirror result=APPLIED value=false afterRestMode=true"
timeout_ms: 3000
```

runner 在 3000ms 内没有从 logcat 缓冲区读到 `owner=RestMode` 和 `result=APPLIED`，所以失败。

### 3.4 失败报告进一步证明 logcat 没有采集到目标日志

失败报告目录中：

```text
device.logcat  0 bytes
```

当前 YAML 的 logcat 过滤器是：

```yaml
filters:
  - "TestBridge:I"
  - "FsaArbiter:I"
  - "*:S"
```

这表示只保留 tag 为 `TestBridge` 或 `FsaArbiter`、等级至少 INFO 的日志，其它全部静默。`device.logcat` 为空，至少说明在本次窗口内没有捕获到符合过滤器的日志。

## 4. 为什么 Dry-run 会成功

Dry-run 的成功日志中有三个关键现象：

```text
RUN START ... dry_run=True
...
STEP END id=S0052 status=SKIPPED duration_ms=0
STEP END id=S0053 status=SKIPPED duration_ms=0
RUN END status=PASS duration_ms=35
```

代码行为如下：

- `AdbAdapter.run_adb()` 在 `dry_run=True` 时不会执行真实 adb，只返回 `DRY-RUN: ...` 的成功结果。
- `ScenarioEngine._perform_action()` 中 `wait` 在 `dry_run=True` 时不真正 sleep，所以所有 wait 几乎 0ms。
- `ScenarioEngine._assert_log()` 在 `dry_run=True` 时直接返回 `SKIPPED`。
- `ScenarioEngine._assert_order()` 在 `dry_run=True` 时也直接返回 `SKIPPED`。
- `LogcatAdapter.open()` 在 `dry_run=True` 时不会启动 `adb logcat`，只写入一行 `DRY-RUN: logcat capture not started`。

因此 Dry-run 的 PASS 只适合回答：

- YAML 结构是否合法；
- profile 和 variables 能否解析；
- repeat/send/wait/assert/teardown 这些动作能否按顺序被 runner 调度；
- 报告能否生成。

Dry-run 不能回答：

- 车机是否真的收到广播；
- TestBridge 是否存在且已启动；
- FSA 仲裁是否真实发生；
- RestMode 是否真的比 Mirror 退出请求优先；
- 设备日志是否满足断言。

## 5. 本次失败的可能原因排序

### P0：设备端没有输出当前断言需要的日志

证据最强：`device.logcat` 为 0 字节，断言明确缺少 `owner=RestMode` 和 `result=APPLIED`。

需要确认设备端是否真的会用 tag `FsaArbiter` 输出类似：

```text
owner=RestMode ... result=APPLIED
```

如果真实 tag 或文本不同，YAML 断言就需要改。

### P0：TestBridge 只收到了广播，但没有把 payload 转成 FSA 调用

`Broadcast completed: result=0` 不等于业务处理成功。需要在设备端确认：

- 是否安装了 TestBridge；
- 是否声明并导出了 `com.patac.testbridge.ACTION` 对应 receiver；
- receiver 是否读取 `--es payload`；
- payload 字段 `domain/action/owner/displayId/value` 是否和 TestBridge 代码约定一致；
- TestBridge 是否把 `set_rest_mode` 和 `set_screen_off` 转发到真实 FSA 接口。

### P1：logcat 过滤器过窄

当前只看 `TestBridge:I` 和 `FsaArbiter:I`。如果实际日志 tag 是 `PatacFsaManager`、`PatacHudManager`、`FSA`、`RestMode` 或其它 tag，当前过滤器会把真实日志全部过滤掉。

建议临时改宽：

```yaml
filters:
  - "*:I"
```

或先手动执行：

```powershell
adb logcat -c
adb logcat -v threadtime | findstr /i "TestBridge FsaArbiter RestMode APPLIED Mirror set_screen_off set_rest_mode"
```

确认真实日志文本后，再收窄过滤器。

### P1：断言文本和真实日志字段不一致

当前断言假设真实日志里一定包含：

```text
owner=RestMode
result=APPLIED
```

如果真实日志写成 `owner: RestMode`、`source=RestMode`、`apply=true`、`decision=APPLIED`，断言也会失败。测试脚本不能猜业务日志，必须和设备端真实日志字段对齐。

### P2：3000ms 超时时间不够

本次 10 轮发送广播约耗时 4.8s，断言只额外等 3s。如果设备端处理、日志写入或 logcat 启动慢，可能超过 3s。可以临时调到 `timeout_ms: 10000` 验证，但从 `device.logcat=0` 看，首要问题仍是“没有采到目标日志”，不是单纯超时。

## 6. 建议排查顺序

1. 先运行 `doctor`，确认 adb 和目标设备连接正常。
2. 手动清 logcat，然后手动发一次 TestBridge 广播，观察是否出现任何 TestBridge/FSA 日志。
3. 临时把 YAML 中 logcat filter 改成 `*:I` 或增加实际 tag，确认是否只是过滤器过窄。
4. 打开失败报告中的 `device.logcat`、`runner.log` 和 `result.json`，确认广播返回与日志断言是否一致。
5. 如果始终没有 TestBridge 日志，优先检查设备端 TestBridge 是否安装、receiver 是否匹配 action、payload 格式是否匹配。
6. 如果有日志但字段不同，更新 YAML 的 `contains/not_contains/order`。
7. 如果字段正确但偶发失败，再调大 `repeat_count`、`restmode_on_delay_ms`、`mirror_exit_delay_ms` 做竞态扫描。

## 7. 对初学者的判断规则

看这类场景时先分清三层：

| 层级 | 日志现象 | 能证明什么 | 不能证明什么 |
|---|---|---|---|
| runner 层 | STEP PASS | Python runner 调度成功 | 业务一定正确 |
| ADB 层 | Broadcast completed result=0 | adb/am 命令成功返回 | receiver 一定正确处理 |
| 业务层 | owner=RestMode result=APPLIED | FSA 仲裁真实发生 | 其它隐藏状态一定都正确 |

本次失败停在业务层：runner 层和 ADB 层大体跑通，但业务层日志没有出现。

## 8. 和 SGM FSA 链路的关系

历史分析中，沉浸观影退出到 FSA 的关键链路是：

```text
PatacTurnOffViewModel.switchTurnOffState()
-> SetTurnOffStateCompleUseCase
-> PatacHudRepository
-> PatacHudManager.setTurnOffState()
-> PatacFsaManager.invokeMethod(..., "setSetScreenOffState", ...)
```

这个历史结论用于理解“为什么要测试 RestMode 与 Mirror 的仲裁”：多个业务可能写同一个屏幕关闭/FSA 状态，必须靠 owner、priority、stale event、抑制窗口等规则避免后到事件覆盖高优先级状态。

但本次 CanTestRunner 的失败证据只来自 runner 日志和报告文件。要确认真实业务根因，还需要回到设备端 TestBridge/FSA 代码与完整 logcat 继续核对。
