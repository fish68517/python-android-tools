# TestBridge 功能与业务说明

## 1. 背景

`CanTestRunner` 的 YAML 场景已经可以通过 Windows 侧执行 ADB、广播、logcat 断言和证据收集。`immersive_restmode_arbitration.yaml` 中使用了：

```text
com.patac.testbridge.ACTION
```

但设备没有安装 TestBridge，且项目下原本也没有 TestBridge 代码。因此真实运行时，Windows 侧虽然可以发出 `adb shell am broadcast`，但设备端没有稳定的接收者把 payload 转成 FSA/业务调用，也不会输出 `TestBridge`、`FsaArbiter` 这类断言日志。

本目录下新建的 `TestBridge` 是一个最小 Android 桥接 App 框架，用于补齐这层设备端入口。

## 2. TestBridge 主要实现什么

TestBridge 的核心职责是：

1. 接收 CanTestRunner 从 Windows 侧发来的 ADB 广播。
2. 读取广播中的 `payload` JSON 字符串。
3. 按 `domain/action` 分发到对应业务模块。
4. 对 FSA 场景，识别 `set_screen_off`、`set_rest_mode` 等动作。
5. 输出稳定、可断言的 logcat 日志。
6. 在 `RealFsaBridge` 中接入真实 Framework/vendor/FSA API。

一句话概括：TestBridge 是 Windows 自动化脚本和车机内部受保护业务接口之间的调试桥。

## 3. 当前代码框架

当前框架路径：

```text
E:\tools\CanTestRunner\TestBridge
```

主要文件：

| 文件 | 作用 |
|---|---|
| `settings.gradle` | Android Gradle 工程入口。 |
| `build.gradle` | 根 Gradle 配置。 |
| `app/build.gradle` | App 模块配置，包名是 `com.patac.testbridge`。 |
| `AndroidManifest.xml` | 声明导出的 `TestBridgeReceiver`。 |
| `BridgeConstants.java` | 统一维护 action、extra、log tag。 |
| `BridgePayload.java` | 解析 `payload` JSON。 |
| `BridgeResult.java` | 表达 APPLIED、REJECTED、IGNORED 等结果。 |
| `TestBridgeReceiver.java` | 广播入口。 |
| `BridgeRouter.java` | 按 domain 分发业务。 |
| `FsaBridge.java` | FSA 桥接接口。 |
| `StubFsaBridge.java` | 不依赖车机 jar 的模拟仲裁实现，保留给离线调试。 |
| `RealFsaBridge.java` | 当前默认真实桥，调用 `setSetScreenOffState(value, 101)`。 |

## 4. 广播协议

CanTestRunner 发送的广播形态是：

```powershell
adb shell am broadcast -a com.patac.testbridge.ACTION --es payload "{...}"
```

payload 示例：

```json
{
  "domain": "fsa",
  "action": "set_rest_mode",
  "owner": "RestMode",
  "displayId": 0,
  "value": true
}
```

字段含义：

| 字段 | 含义 |
|---|---|
| `domain` | 业务域。当前先支持 `fsa`。 |
| `action` | 业务动作，例如 `set_screen_off`、`set_rest_mode`。 |
| `owner` | 发起方，例如 `Mirror`、`RestMode`。 |
| `displayId` | 目标显示屏。 |
| `value` | 目标状态。 |

## 5. FSA 业务逻辑

当前默认使用 `RealFsaBridge`。根据最新调查，小憩模式和沉浸/投屏模式最终都可以落到同一套 FSA 接口：

```text
setSetScreenOffState(value, 101)
```

因此 TestBridge 的真实桥采用薄封装方式，不复制 `SGMDisplayMirror` 的 `PatacHudManager` / `PatacFsaManager` 整套业务代码，只做以下事情：

1. 通过 `PatacServiceManager.newInstance(context)` 获取服务管理器。
2. 通过 `PATAC_REMOTE_SETTINGS_SERVICE` 获取 RemoteSettings manager。
3. 反射调用 `setSetScreenOffState(boolean, int)`。
4. 第二个参数固定使用 `101`，与 `SGMDisplayMirror` 中 `PatacHudManager.setTurnOffState()` 保持一致。
5. 输出 `FsaArbiter` 日志，供 YAML 场景断言。

当前规则：

1. 收到 `set_rest_mode` 时，更新 `restModeActive` 状态，并输出 `owner=RestMode ... result=APPLIED`。
2. `set_rest_mode` 和允许通过的 `set_screen_off` 都会调用 `setSetScreenOffState(value, 101)`。
3. 收到 `set_screen_off` 且 `owner=Mirror`、`value=false`、同时 RestMode 已激活时，返回 `REJECTED reason=rest_mode_priority`，不再向下调用 FSA，避免低优先级 Mirror 退出请求覆盖小憩模式状态。

`StubFsaBridge` 仍然保留，用于没有车机 framework/vendor jar 时离线验证广播协议和日志断言。

## 5.1 依赖接入方式

不建议把 `SGMDisplayMirror` 的所有 jar 或业务模块整体拷入 TestBridge。当前采用 `compileOnly` 方式，只在编译期引用车机 framework/vendor API，运行时由车机系统提供真实类。

依赖配置在 `app/build.gradle`：

```gradle
dependencies {
    compileOnly "com.patac.framework:patacframework_vcupro:+"
    compileOnly "com.bosch.framework:framework_vcupro:14.v4.2539.5"
    compileOnly "com.patac.framework:android.car_vcupro:14.v4.2432.6"
}
```

私有 Maven 仓库配置在 `settings.gradle`：

```gradle
maven {
    url 'https://info-maven.apps.saic-gm.com/repository/maven-public/'
    allowInsecureProtocol = true
}
```

## 6. 输出日志

YAML 场景当前过滤：

```yaml
filters:
  - "TestBridge:I"
  - "FsaArbiter:I"
  - "*:S"
```

所以 TestBridge 必须输出这两个 tag。

示例日志：

```text
TestBridge: request domain=fsa action=set_rest_mode owner=RestMode displayId=0 value=true
FsaArbiter: decision owner=RestMode action=set_rest_mode displayId=0 value=true afterRestMode=false result=APPLIED
TestBridge: response domain=fsa action=set_rest_mode owner=RestMode result=APPLIED
```

这些日志会被 CanTestRunner 的 `assert_log` 和 `assert_order` 使用。

## 7. 后续如何接入真实业务

当前框架默认使用：

```java
new RealFsaBridge()
```

后续如果还要扩展其它真实业务 API，建议继续遵循薄桥原则：

1. 优先直接接最终 FSA/service API。
2. 不把 `SGMDisplayMirror` 的 UI、ViewModel、UseCase、Repository 整套链路搬进 TestBridge。
3. TestBridge 只负责协议转换、优先级保护、调用真实 API、输出稳定日志。

真实接入时要补齐：

- 系统签名或 platform 权限；
- vendor/framework jar 依赖；
- FSA 接口参数映射；
- 异常处理和错误日志；
- owner、priority、afterRestMode、result 等稳定审计字段。

## 8. 当前边界

当前仍有边界：

- 已配置独立 Gradle Wrapper，并已验证可生成 debug APK。
- 尚未处理系统签名和受保护权限。
- 当前生成的是 debug APK，是否能在车机上真正调用 FSA 仍取决于目标设备权限和签名策略。
- `RealFsaBridge` 依赖车机系统提供 `patac.manager.*` 相关运行时类。

因此当前 TestBridge 已经具备真实 FSA API 调用入口，但 APK 能否在设备上成功调用，还取决于系统签名、权限、framework/vendor 版本和目标设备是否提供对应 service。

## 9. 和 CanTestRunner 的关系

CanTestRunner 负责：

- 读取 YAML；
- 发 ADB 广播；
- 控制时序；
- 采集 logcat；
- 判断断言；
- 生成报告。

TestBridge 负责：

- 在设备端接收广播；
- 调用或模拟内部业务接口；
- 输出稳定日志。

两者合起来，才能完整验证 `immersive_restmode_arbitration.yaml` 这类涉及设备内部状态的场景。
