# CanTestRunner 第二阶段 GUI 实施说明

## 1. 实施结论

第二阶段第一部分已经完成 PySide6 桌面 GUI。GUI 是 CLI 的可视化编排层，不复制 ScenarioEngine、Adapter、断言或报告逻辑。

版本：`0.2.0`

本次验证交付目录：

```text
E:\tools\CanTestRunner\release\20260718_170230\
```

校验值：

```text
CanTestRunner.exe  SHA-256 70DB1D440DDD23C215B45E521543ED9444E4D7C4067CF7CB56261C1B3CE85607
ScenarioRunner.exe SHA-256 EF52588BCC3BE7E5306696F438237909464D28D3BCF148966C2A520C55A79417
```

交付程序：

| 程序 | 用途 |
|---|---|
| `CanTestRunner.exe` | 日常双击使用的无控制台 GUI 工作台 |
| `ScenarioRunner.exe` | 命令行、批处理、自动化和 CI |

## 2. 界面预览

![CanTestRunner GUI](images/gui-preview.png)

界面使用左右布局：左侧负责场景、Profile、参数和操作，右侧集中显示完整实时输出，主要区域比例约为 `1:3`。

## 3. 功能范围

### 3.1 场景管理

1. 选择或输入场景目录。
2. 递归扫描 `.yaml` 和 `.yml`。
3. 显示有效、无效场景数量及具体错误。
4. 按场景名称或相对路径筛选。
5. 记忆上次场景目录和选中场景。

### 3.2 运行配置

1. 根据 YAML 动态加载 Profile。
2. 展示场景名称和描述。
3. 将嵌套变量展开为可编辑参数表。
4. 修改项通过 CLI `--set key=value` 传入，不回写原 YAML。
5. 支持 Dry-run，不向设备发送 ADB 指令。

### 3.3 执行与输出

1. `校验场景` 对应 CLI `validate`。
2. `设备诊断` 对应 CLI `doctor`。
3. `运行场景` 对应 CLI `run`。
4. `停止` 先发送 terminate，3 秒后仍未退出则在 Windows 上终止整个 PyInstaller 进程树，避免遗留 CLI 子进程。
5. 使用 `QProcess` 流式合并 stdout/stderr，实时更新输出栏。
6. 显示实际命令、进程 PID、退出码和执行状态。

### 3.4 快捷操作

1. 清除或复制输出。
2. 打开最新 `result.html`。
3. 打开日志、场景和报告目录。
4. 任务执行期间禁用重复运行按钮，只保留停止操作。

## 4. 架构关系

```mermaid
flowchart LR
    A["CanTestRunner GUI"] --> B["场景/Profile/参数编辑"]
    B --> C["QProcess 命令构造"]
    C --> D["ScenarioRunner CLI"]
    D --> E["ScenarioEngine"]
    E --> F["AdapterManager"]
    E --> G["Assertion/Report"]
    D --> H["stdout/stderr"]
    H --> A
    G --> I["JSON/HTML/Logcat/Artifacts"]
    A --> I
```

这样设计有三个直接收益：

1. GUI 与 CLI 的执行结果一致，不产生两套业务逻辑。
2. GUI 崩溃或关闭不会污染 Runner 核心状态；运行中的 CLI 子进程可明确停止。
3. 后续增加场景队列、批量运行和历史报告时，不需要修改 Adapter。

## 5. 日志设计

```text
logs/
  ScenarioRunnerGUI.log   GUI 启动、按钮操作、子进程状态和 GUI 异常
  ScenarioRunner.log      CLI 参数、场景结果、退出码和 CLI 异常
reports/<run>/
  runner.log              场景每一步执行明细
  device.logcat           设备日志
```

GUI 和 CLI 使用独立日志文件，避免两个进程同时轮转同一个文件。两类日志均为单文件 2 MB、最多 5 个备份。

## 6. 验证范围

自动化测试覆盖：

1. GUI 扫描 3 个现有示例场景。
2. Profile 和变量表动态加载。
3. 嵌套变量与随机变量的展示。
4. GUI 真实启动 CLI `validate` 子进程。
5. 实时输出中收到 `VALID` 和退出码 `0`。
6. 原有 CLI、Adapter、变量、断言和报告回归测试。

界面通过 Windows Qt 平台实际渲染并生成预览图，确认中文字体、左右布局、按钮状态和输出区域正常。

## 7. 下一步边界

本次先完成单场景 GUI。后续第二阶段可继续增加：

1. 场景队列与批量运行。
2. 并行/竞态时间轴编辑器。
3. 历史报告列表与失败步骤定位。
4. 设备下拉列表、自动刷新和多设备并行。
5. Adapter 插件管理和 Bridge App 状态面板。
