# Copilot Chat Conversation Export: App 安装失败原因分析

**User:** @hongwen-sgm
**Thread URL:** https://github.com/copilot/c/a85779cf-9dc2-49ee-bc6e-012f4af4b43f

## @hongwen-sgm

PS C:\Users\Administrator> adb install E:\tools\CanTestRunner\TestBridge\app\build\outputs\apk\debug\app-debug.apk
Performing Streamed Install

[GUI] 开始检测：TestBridge
[GUI] 子进程已启动，PID=31148
[TestBridge] 开始检测设备端 TestBridge
[TestBridge] package=com.patac.testbridge
[TestBridge] component=com.patac.testbridge/.receiver.TestBridgeReceiver
[TestBridge] action=com.patac.testbridge.ACTION
[CMD] adb version
[PASS] ADB 可执行：Android Debug Bridge version 1.0.41
[CMD] adb devices
[PASS] 目标设备：serial=363aa7aa; state=device
[CMD] adb shell pm path com.patac.testbridge
[FAIL] App 未安装或包名不匹配：return_code=1
[CMD] adb shell dumpsys package com.patac.testbridge
[FAIL] Receiver 未在 dumpsys package 中找到：com.patac.testbridge.receiver.TestBridgeReceiver
[CMD] adb logcat -c
[CMD] adb shell am broadcast -a com.patac.testbridge.ACTION -n com.patac.testbridge/.receiver.TestBridgeReceiver --es payload {\"domain\":\"fsa\",\"action\":\"health_check\",\"owner\":\"CanTestRunner\",\"displayId\":0,\"value\":false}
[PASS] 广播命令已发送：Broadcasting: Intent { act=com.patac.testbridge.ACTION dat=action: flg=0x400000 cmp=com.patac.testbridge/.receiver.TestBridgeReceiver (has extras) } Broadcast completed: result=0
[CMD] adb logcat -d -v time -s TestBridge:I FsaArbiter:I *:S
[FAIL] 广播接收无效：未在 logcat 中同时看到 request、response、FsaArbiter 三类健康检查日志
[INFO] 期望日志片段：
[INFO]   TestBridge: request domain=fsa action=health_check owner=CanTestRunner
[INFO]   FsaArbiter: decision owner=CanTestRunner result=IGNORED ... unsupported_fsa_action_health_check
[INFO]   TestBridge: response domain=fsa action=health_check owner=CanTestRunner result=IGNORED
[INFO] 当前没有抓到 TestBridge/FsaArbiter 相关日志
[TestBridge] 检测结论：FAIL，请优先检查包名、Receiver、安装用户、签名权限和 logcat 输出。
[GUI] 执行失败，退出码=1

我已经将app安装到车机设备了，但是没有检测到app,这是什么原因

## Copilot

根据日志分析，有以下几个可能原因：

---

## 核心问题：App 已安装但检测工具未找到

日志明确显示：
```
[FAIL] App 未安装或包名不匹配：return_code=1
```
但你说已经安装成功，说明**安装和检测用户不一致**，或存在其他问题。

---

## 可能原因及排查步骤

### ① 最可能：安装到了错误的用户（多用户问题）

车机（Android Automotive）通常有多个用户（驾驶员/副驾/系统用户等）。`adb install` 默认安装到**当前激活用户**，而 `adb shell pm path` 默认查询 **user 0**，两者可能不一致。

**排查命令：**
```bash
# 查看所有用户
adb shell pm list users

# 查找 app 实际安装在哪个用户下
adb shell pm list packages --user 0 | findstr testbridge
adb shell pm list packages --user 10 | findstr testbridge  # 依次尝试其他用户ID
```

**解决方案：**
```bash
# 强制安装到 user 0
adb install --user 0 E:\tools\CanTestRunner\TestBridge\app\build\outputs\apk\debug\app-debug.apk
```

---

### ② 签名/权限问题导致安装实际失败

虽然 `adb install` 输出了 `Performing Streamed Install`，但没看到 **"Success"** 字样，可能安装实际上失败了。

**验证是否真的安装成功：**
```bash
adb shell pm list packages | findstr testbridge
```

---

### ③ 包名不匹配

确认 APK 里实际的包名是否真的是 `com.patac.testbridge`：
```bash
# Windows 用 aapt 检查 APK 包名
aapt dump badging E:\tools\CanTestRunner\TestBridge\app\build\outputs\apk\debug\app-debug.apk | findstr package
```

---

### ④ 车机设备特殊限制

部分车机系统对第三方 APK 有签名校验或安装白名单，`adb install` 表面成功但实际被系统拦截。

**检查是否有安装限制：**
```bash
adb shell logcat -d | findstr "PackageManager"
```

---

## 推荐操作顺序

```bash
# Step 1：确认安装用户
adb shell pm list users

# Step 2：在所有用户中搜索包
adb shell pm list packages -a | findstr testbridge

# Step 3：重新安装并指定 user 0
adb install --user 0 E:\tools\CanTestRunner\TestBridge\app\build\outputs\apk\debug\app-debug.apk

# Step 4：验证
adb shell pm path com.patac.testbridge
```

---

**最大概率原因是多用户问题**，先执行 `adb shell pm list packages -a | findstr testbridge` 确认 app 装在哪个用户下，再用 `--user 0` 重装即可。

## @hongwen-sgm

```
PS C:\Users\Administrator> adb shell pm list users
Users:
        UserInfo{0:司机:813} running
        UserInfo{10:Driver:412} running
PS C:\Users\Administrator> adb shell pm list packages --user 0 | findstr testbridge
PS C:\Users\Administrator> adb shell pm list packages --user 10 | findstr testbridge
```

## Copilot

两个用户下都找不到 `testbridge` 包，说明 **app 实际上并没有安装成功**。

---

## 原因分析

`adb install` 输出 `Performing Streamed Install` 之后没有看到 **`Success`**，安装很可能被车机系统拒绝了。

---

## 立即执行以下命令确认

### Step 1：重新安装并观察完整输出
```bash
adb install -r -t E:\tools\CanTestRunner\TestBridge\app\build\outputs\apk\debug\app-debug.apk
```
> 注意看最后一行，**必须出现 `Success`** 才算真正安装成功

### Step 2：如果失败，查看具体错误原因
```bash
adb logcat -d -s PackageManager:* installd:* | findstr -i "testbridge\|fail\|error\|denied\|reject"
```

---

## 常见安装失败错误及解决方案

| 错误信息 | 原因 | 解决方案 |
|---|---|---|
| `INSTALL_FAILED_VERIFICATION_FAILURE` | 车机有安装验证白名单 | 需要禁用验证或使用系统签名 |
| `INSTALL_FAILED_UPDATE_INCOMPATIBLE` | 已有残留签名冲突 | `adb uninstall com.patac.testbridge` 后重装 |
| `INSTALL_FAILED_USER_RESTRICTED` | 用户被限制安装 | 指定用户安装：`adb install --user 0 ...` |
| `INSTALL_PARSE_FAILED_NO_CERTIFICATES` | APK 未签名 | 需要对 APK 进行签名 |
| `INSTALL_FAILED_OLDER_SDK` | APK minSdkVersion 不兼容 | 检查 APK 目标 SDK 版本 |

---

**请把 Step 1 的完整输出粘贴过来**，就能精确定位原因。
