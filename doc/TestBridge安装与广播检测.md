# TestBridge 安装与广播检测

## 1. 检测目标

你已经通过下面命令安装了 TestBridge：

```powershell
adb install E:\tools\CanTestRunner\TestBridge\app\build\outputs\apk\debug\app-debug.apk
```

安装成功只说明 APK 被写入设备，不等于场景一定可用。真正可用需要同时满足：

1. 设备能被 `adb` 正常识别。
2. 设备上存在包名 `com.patac.testbridge`。
3. 包里声明了广播接收器 `com.patac.testbridge/.receiver.TestBridgeReceiver`。
4. CanTestRunner 能向这个 Receiver 发广播。
5. Receiver 收到广播后，能在 logcat 输出 `TestBridge` 和 `FsaArbiter` 日志。

其中第 5 点最关键。因为 YAML 场景最终不是判断 `adb install`，而是通过 logcat 判断设备端业务是否真的执行到了 TestBridge。

## 2. 一键检测方式

当前 CanTestRunner 已新增命令：

```powershell
python -m scenario_runner testbridge
```

如果使用打包后的 CLI，则是：

```powershell
E:\tools\CanTestRunner\release\ScenarioRunner.exe testbridge
```

GUI 工作台中也新增了按钮：

```text
检测 TestBridge
```

点击后会在右侧“实时输出”栏打印每一步检测结果。

## 3. 多设备时如何指定设备

如果 `adb devices` 下有多台设备，必须指定序列号，否则工具不知道该检查哪一台。

命令行方式：

```powershell
python -m scenario_runner testbridge --serial 设备序列号
```

GUI 方式：

如果当前选中的 YAML 场景 adapter 中配置了 `serial`，GUI 会自动把这个 serial 带给 TestBridge 检测命令。没有配置时会使用默认 `adb` 目标。

## 4. 工具内部做了哪些检查

### 4.1 检查 adb 是否可用

等价命令：

```powershell
adb version
```

通过标准：

- 命令能执行。
- 能返回 `Android Debug Bridge version ...`。

失败常见原因：

- 没有安装 Android platform-tools。
- `adb.exe` 不在 `PATH`。
- GUI 使用的运行环境找不到 `adb`。

### 4.2 检查目标设备是否在线

等价命令：

```powershell
adb devices
```

通过标准：

- 只有一台设备时，该设备状态必须是 `device`。
- 多台设备时，需要指定 `--serial`。

常见状态含义：

| 状态 | 含义 | 处理方式 |
|---|---|---|
| `device` | 正常在线 | 可以继续检测 |
| `unauthorized` | 设备未授权当前电脑 | 在设备弹窗中允许 USB 调试 |
| `offline` | ADB 连接异常 | 重新插拔 USB，或执行 `adb kill-server` / `adb start-server` |
| 多台 `device` | 目标不唯一 | 使用 `--serial` 指定设备 |

### 4.3 检查 App 是否安装

等价命令：

```powershell
adb shell pm path com.patac.testbridge
```

通过标准：

输出类似：

```text
package:/data/app/~~xxx/com.patac.testbridge-xxx/base.apk
```

失败常见原因：

- APK 没有安装成功。
- 安装到了其他 Android 用户下。
- 包名不是 `com.patac.testbridge`。

### 4.4 检查 Receiver 是否声明

等价命令：

```powershell
adb shell dumpsys package com.patac.testbridge
```

通过标准：

输出中能找到：

```text
com.patac.testbridge.receiver.TestBridgeReceiver
```

如果包存在但 Receiver 不存在，说明安装的 APK 不是当前 TestBridge 工程生成的 APK，或者 Manifest 没有正确声明广播接收器。

### 4.5 发送健康检查广播

工具发送的是显式广播，不依赖系统隐式广播分发：

```powershell
adb shell am broadcast `
  -a com.patac.testbridge.ACTION `
  -n com.patac.testbridge/.receiver.TestBridgeReceiver `
  --es payload "{\"domain\":\"fsa\",\"action\":\"health_check\",\"owner\":\"CanTestRunner\",\"displayId\":0,\"value\":false}"
```

这里故意使用 `action=health_check`。原因是：

- 它能进入 TestBridge 的广播接收和路由逻辑。
- 它不会调用真实 FSA API。
- 它不会改变小憩模式、熄屏状态或投屏状态。
- 预期结果是 `IGNORED`，这表示广播确实被 TestBridge 收到，只是业务动作被识别为健康检查。

### 4.6 检查 logcat

工具会先清空 logcat：

```powershell
adb logcat -c
```

发送广播后读取相关 tag：

```powershell
adb logcat -d -v time -s TestBridge:I FsaArbiter:I *:S
```

通过标准是同时看到三类日志：

```text
TestBridge: request domain=fsa action=health_check owner=CanTestRunner
FsaArbiter: decision owner=CanTestRunner result=IGNORED ... unsupported_fsa_action_health_check
TestBridge: response domain=fsa action=health_check owner=CanTestRunner result=IGNORED
```

如果 `am broadcast` 显示成功，但 logcat 没有这些日志，优先检查：

- 是否装错 APK。
- 是否发到了错误设备。
- Receiver 是否被禁用。
- 当前设备用户是否不是安装 APK 的用户。
- logcat 是否被 ROM 权限策略过滤。

## 5. GUI 输出怎么看

GUI 点击“检测 TestBridge”后，实时输出栏会出现类似：

```text
[TestBridge] 开始检测设备端 TestBridge
[PASS] ADB 可执行：Android Debug Bridge version 1.0.41
[PASS] 目标设备：serial=xxx; state=device
[PASS] App 已安装：package:/data/app/...
[PASS] Receiver 已声明：com.patac.testbridge.receiver.TestBridgeReceiver
[PASS] 广播命令已发送：Broadcast completed: result=0
[PASS] 广播接收有效：logcat 已看到 TestBridge request/response 和 FsaArbiter 路由日志
[TestBridge] 检测结论：PASS，设备端 TestBridge 已安装，并且可以收到 CanTestRunner 广播。
```

只要最后结论是 `PASS`，说明 CanTestRunner 到设备端 TestBridge 的基础链路是通的。后续如果具体 FSA 场景失败，就应该继续分析真实 FSA API 调用结果、权限、签名、service 连接状态，而不是再怀疑“广播收不到”。

如果最后结论是 `FAIL`，先按输出中第一个 `[FAIL]` 处理。第一个失败点通常就是根因。
