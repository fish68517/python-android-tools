from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from scenario_runner.scenario import apply_profile, load_scenario
from scenario_runner.variables import VariableResolver


def build_scenario_analysis(
    scenario_path: Path,
    profile: str,
    overrides: list[str] | None = None,
) -> str:
    scenario = apply_profile(load_scenario(scenario_path), profile)
    resolver = VariableResolver(
        scenario.get("variables", {}),
        profile=scenario.get("_profile", {}),
        runtime={"run_id": "VALIDATE", "report_dir": "reports/VALIDATE"},
        overrides=overrides,
    )
    resolved = {
        "adapters": resolver.resolve(scenario.get("adapters", {})),
        "setup": resolver.resolve(scenario.get("setup", [])),
        "steps": resolver.resolve(scenario.get("steps", [])),
        "assertions": resolver.resolve(scenario.get("assertions", [])),
        "teardown": resolver.resolve(scenario.get("teardown", [])),
    }

    lines = [
        "[GUI] 场景功能与业务分析",
        f"  场景名称：{scenario.get('name', '<未命名>')}",
        f"  场景描述：{scenario.get('description') or '未填写 description，建议补充业务目的。'}",
        f"  使用 Profile：{profile}",
        "",
        "  1. 这个场景想验证什么",
        f"     {_scenario_goal(scenario, resolved)}",
        "",
        "  2. 运行前会使用哪些参数",
    ]
    variable_lines = _format_variables(resolver.variables)
    lines.extend(variable_lines or ["     未定义 variables。"])

    lines.extend(["", "  3. 会连接哪些能力 / 适配器"])
    adapter_lines = _format_adapters(resolved["adapters"])
    lines.extend(adapter_lines or ["     未定义 adapters，场景只能执行 wait/repeat 等本地动作。"])

    for title, key in (
        ("4. setup：正式步骤前的准备动作", "setup"),
        ("5. steps：核心执行流程", "steps"),
        ("6. assertions：判断场景是否通过的条件", "assertions"),
        ("7. teardown：结束后的证据收集 / 清理", "teardown"),
    ):
        lines.extend(["", f"  {title}"])
        step_lines = _format_steps(resolved[key])
        lines.extend(step_lines or ["     无。"])

    lines.extend(
        [
            "",
            "  8. 初学者解读",
            f"     {_beginner_notes(scenario, resolved)}",
            "",
            "  9. 通过 / 失败含义",
            f"     {_pass_fail_notes(resolved)}",
        ]
    )
    return "\n".join(lines)


def _scenario_goal(scenario: dict[str, Any], resolved: dict[str, Any]) -> str:
    description = str(scenario.get("description") or "").strip()
    assertions = resolved.get("assertions", [])
    if description:
        if assertions:
            return f"{description} 最终用 {len(assertions)} 个断言判断结果是否符合预期。"
        return f"{description} 当前没有断言，只能验证流程能否跑完。"
    if assertions:
        return "场景未写 description，主要目标需要从断言反推：执行步骤后检查断言是否满足。"
    return "场景未写 description，也没有断言；它更像流程脚本，不像完整测试用例。"


def _format_variables(variables: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    for name, value in variables.items():
        lines.append(f"     - {name} = {_compact(value)}：{_variable_meaning(name, value)}")
    return lines


def _format_adapters(adapters: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    for name, config in adapters.items():
        adapter_type = config.get("type") if isinstance(config, dict) else "<未知>"
        lines.append(f"     - {name} ({adapter_type})：{_adapter_meaning(str(adapter_type), config)}")
    return lines


def _format_steps(steps: list[Any], indent: str = "     ") -> list[str]:
    lines: list[str] = []
    for index, step in enumerate(steps, start=1):
        if not isinstance(step, dict):
            lines.append(f"{indent}{index}. 非法步骤：{step!r}")
            continue
        name = step.get("name") or f"step_{index}"
        action = step.get("action", "<未知>")
        adapter = step.get("adapter")
        suffix = f"，adapter={adapter}" if adapter else ""
        lines.append(f"{indent}{index}. {name}：action={action}{suffix}")
        lines.append(f"{indent}   作用：{_action_meaning(step)}")
        if action == "repeat":
            child_steps = step.get("steps", [])
            if child_steps:
                lines.append(f"{indent}   循环内部步骤：")
                lines.extend(_format_steps(child_steps, indent + "     "))
    return lines


def _action_meaning(step: dict[str, Any]) -> str:
    action = step.get("action")
    if action == "adb":
        return f"通过 ADB 执行命令 `{_format_command(step.get('command'))}`。"
    if action == "send":
        params = step.get("params", {})
        return f"发送广播或桥接消息，参数为 `{_compact(params)}`。"
    if action == "query":
        params = step.get("params", {})
        return f"查询 ContentProvider 或状态接口，参数为 `{_compact(params)}`。"
    if action == "wait":
        return f"等待 {step.get('ms')} ms，用于制造时序间隔或等待系统状态变化。"
    if action == "repeat":
        return f"重复执行内部步骤 {step.get('count')} 次，常用于压测、稳定性或时序复现。"
    if action == "assert_log":
        return _assert_log_meaning(step)
    if action == "assert_order":
        order = step.get("order", step.get("contains", []))
        return f"检查日志顺序是否依次出现 `{_compact(order)}`。"
    if action == "collect_artifacts":
        artifacts = step.get("artifacts")
        if artifacts:
            names = [str(item.get("name", "<未命名>")) for item in artifacts if isinstance(item, dict)]
            return f"收集运行证据文件：{', '.join(names)}。"
        return "收集默认 dumpsys 证据，便于失败后定位设备状态。"
    return "未知动作，请检查 DSL 是否需要扩展说明。"


def _assert_log_meaning(step: dict[str, Any]) -> str:
    parts: list[str] = []
    if step.get("contains"):
        parts.append(f"必须包含 `{_compact(step['contains'])}`")
    if step.get("not_contains"):
        parts.append(f"不能包含 `{_compact(step['not_contains'])}`")
    if step.get("regex"):
        parts.append(f"正则匹配 `{_compact(step['regex'])}`")
    if step.get("count"):
        parts.append(f"次数要求 `{_compact(step['count'])}`")
    timeout = step.get("timeout_ms", 0)
    joined = "，".join(parts) if parts else "检查日志条件"
    return f"在 logcat 中等待最多 {timeout} ms，要求{joined}。"


def _beginner_notes(scenario: dict[str, Any], resolved: dict[str, Any]) -> str:
    name = str(scenario.get("name", ""))
    if name == "dry_run_smoke":
        return (
            "这是一个冒烟场景，重点不是验证真实业务，而是验证 Runner 的基础链路："
            "能清理 logcat、能执行 ADB、能解析变量、能执行 repeat/wait、能跑断言、能收集报告。"
        )
    actions = _collect_actions(resolved)
    if "assert_log" in actions or "assert_order" in actions:
        return "这个场景属于日志驱动测试：先操作设备或系统，再用 logcat 中的关键日志判断业务是否发生。"
    if "send" in actions or "query" in actions:
        return "这个场景更偏状态接口测试：通过广播/查询接口推动或读取系统状态。"
    return "这个场景主要验证执行流程本身；如果要成为业务测试，建议补充清晰的断言。"


def _pass_fail_notes(resolved: dict[str, Any]) -> str:
    assertions = resolved.get("assertions", [])
    if not assertions:
        return "没有 assertions 时，只要步骤不报错就会通过，但不能证明业务正确。"
    notes = [
        "通过表示所有核心步骤执行成功，并且 assertions 中的检查条件都满足。"
    ]
    log_assertions = [
        step for step in assertions if isinstance(step, dict) and step.get("action") == "assert_log"
    ]
    if log_assertions:
        notes.append(
            "失败常见原因是设备没有输出预期 log、log tag/文本写错、超时时间太短，或场景实际没有触发对应业务。"
        )
    return "".join(notes)


def _collect_actions(resolved: dict[str, Any]) -> set[str]:
    actions: set[str] = set()

    def visit(steps: list[Any]) -> None:
        for step in steps:
            if not isinstance(step, dict):
                continue
            action = step.get("action")
            if action:
                actions.add(str(action))
            visit(step.get("steps", []))

    for key in ("setup", "steps", "assertions", "teardown"):
        visit(resolved.get(key, []))
    return actions


def _variable_meaning(name: str, value: Any) -> str:
    if name.endswith("_id") or name == "display_id":
        return "通常表示目标屏幕、设备或业务对象编号。"
    if "repeat" in name:
        return "控制重复次数，值越大越接近稳定性/压力测试。"
    if name.endswith("_ms") or "wait" in name or "jitter" in name:
        return "时间参数，单位通常是毫秒。"
    if "seed" in name:
        return "随机种子，用于让随机等待等结果可复现。"
    return f"业务参数，当前解析后的类型是 {type(value).__name__}。"


def _adapter_meaning(adapter_type: str, config: Any) -> str:
    if adapter_type == "adb_shell":
        return "用于执行 adb shell / adb 命令，直接操作 Android 或车机设备。"
    if adapter_type == "adb_logcat":
        output = config.get("output") if isinstance(config, dict) else None
        detail = f"日志会保存到 {output}。" if output else "用于读取设备 logcat。"
        return detail
    if adapter_type == "android_broadcast":
        return "用于通过 adb shell am broadcast 发送 Android 广播。"
    if adapter_type == "android_content":
        return "用于通过 adb shell content 查询 ContentProvider 状态。"
    return "当前工具能识别该适配器，但暂无更细业务说明。"


def _format_command(command: Any) -> str:
    if isinstance(command, list):
        return " ".join(str(item) for item in command)
    return str(command)


def _compact(value: Any) -> str:
    if isinstance(value, (dict, list)):
        return yaml.safe_dump(
            value,
            allow_unicode=True,
            default_flow_style=True,
            sort_keys=False,
        ).strip()
    return str(value)
