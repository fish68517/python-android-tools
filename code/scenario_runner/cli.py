from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from pathlib import Path
from typing import Any

from scenario_runner import __version__
from scenario_runner.app_logging import (
    close_app_logging,
    configure_app_logging,
    resolve_app_dir,
)
from scenario_runner.adapters import AdapterManager
from scenario_runner.engine import ScenarioEngine
from scenario_runner.errors import ScenarioRunnerError, ScenarioValidationError
from scenario_runner.scenario import apply_profile, load_scenario
from scenario_runner.test_bridge import run_test_bridge_check
from scenario_runner.variables import VariableResolver


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ScenarioRunner",
        description="Execute YAML scenarios through pluggable device adapters.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="Run one YAML scenario")
    _add_scenario_arguments(run_parser)
    run_parser.add_argument(
        "--reports",
        default="reports",
        help="Report root directory (default: reports)",
    )
    run_parser.add_argument(
        "--set",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="Override a scenario variable; may be repeated",
    )
    run_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Resolve and execute the flow without sending ADB commands",
    )

    validate_parser = subparsers.add_parser(
        "validate", help="Validate YAML syntax, profile, adapters, and variables"
    )
    _add_scenario_arguments(validate_parser)
    validate_parser.add_argument("--set", action="append", default=[], metavar="KEY=VALUE")

    list_parser = subparsers.add_parser("list", help="List YAML scenarios")
    list_parser.add_argument(
        "--scenarios",
        default="scenarios",
        help="Directory containing YAML scenarios",
    )

    doctor_parser = subparsers.add_parser(
        "doctor", help="Check ADB executable and target-device connectivity"
    )
    _add_scenario_arguments(doctor_parser)
    doctor_parser.add_argument("--set", action="append", default=[], metavar="KEY=VALUE")

    testbridge_parser = subparsers.add_parser(
        "testbridge", help="Check whether TestBridge is installed and can receive broadcasts"
    )
    testbridge_parser.add_argument("--adb", default="adb", help="ADB executable path")
    testbridge_parser.add_argument("--serial", help="ADB device serial")
    testbridge_parser.add_argument(
        "--package",
        default="com.patac.testbridge",
        help="TestBridge package name",
    )
    testbridge_parser.add_argument(
        "--component",
        default="com.patac.testbridge/.receiver.TestBridgeReceiver",
        help="Explicit broadcast receiver component",
    )
    testbridge_parser.add_argument(
        "--timeout",
        type=float,
        default=10,
        help="Timeout seconds for each adb command",
    )

    return parser


def main(argv: list[str] | None = None) -> int:
    raw_args = list(sys.argv[1:] if argv is None else argv)
    app_dir = resolve_app_dir()
    logger, log_path = configure_app_logging(app_dir)
    logger.info(
        "START version=%s frozen=%s executable=%s cwd=%s argv=%s",
        __version__,
        bool(getattr(sys, "frozen", False)),
        sys.executable,
        os.getcwd(),
        _redact_args(raw_args),
    )
    parser = build_parser()
    if not raw_args:
        exit_code = _show_double_click_help(parser, app_dir, log_path, logger)
        logger.info("END command=double_click_help exit_code=%s", exit_code)
        close_app_logging(logger)
        return exit_code
    try:
        args = parser.parse_args(raw_args)
    except SystemExit as error:
        if error.code == 0:
            logger.info("PARSER_EXIT exit_code=0 argv=%s", _redact_args(raw_args))
        else:
            logger.warning(
                "ARGUMENT_ERROR exit_code=%s argv=%s",
                error.code,
                _redact_args(raw_args),
            )
        close_app_logging(logger)
        raise

    try:
        if args.command == "run":
            exit_code = _run(args)
        elif args.command == "validate":
            exit_code = _validate(args)
        elif args.command == "list":
            exit_code = _list(args)
        elif args.command == "doctor":
            exit_code = _doctor(args)
        elif args.command == "testbridge":
            exit_code = _testbridge(args)
        else:
            parser.error(f"Unknown command: {args.command}")
            exit_code = 2
    except ScenarioRunnerError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        logger.error("RUNNER_ERROR command=%s error=%s", args.command, error)
        exit_code = 2
    except KeyboardInterrupt:
        print("Interrupted by user", file=sys.stderr)
        logger.warning("INTERRUPTED command=%s", args.command)
        exit_code = 130
    except Exception as error:
        print(f"ERROR: unexpected runner failure: {type(error).__name__}: {error}", file=sys.stderr)
        logger.exception("UNEXPECTED_ERROR command=%s", args.command)
        exit_code = 2
    logger.info("END command=%s exit_code=%s", args.command, exit_code)
    close_app_logging(logger)
    return exit_code


def _show_double_click_help(
    parser: argparse.ArgumentParser,
    app_dir: Path,
    log_path: Path,
    logger: logging.Logger,
) -> int:
    scenarios_dir = app_dir / "scenarios"
    print(f"ScenarioRunner {__version__}")
    print("=" * 64)
    print("程序已正常启动。ScenarioRunner 是命令行场景测试工具。")
    print("本次未提供 run/list/validate/doctor 子命令，因此没有执行测试场景。")
    print()
    parser.print_help()
    print()
    print("常用命令：")
    gui_path = app_dir / "CanTestRunner.exe"
    if gui_path.is_file():
        print(f'  GUI 工作台：双击 "{gui_path}"')
    print(f'  ScenarioRunner.exe list --scenarios "{scenarios_dir}"')
    print(
        "  ScenarioRunner.exe run --scenario "
        f'"{scenarios_dir / "examples" / "dry_run_smoke.yaml"}" --dry-run'
    )
    print()
    if scenarios_dir.is_dir():
        files = sorted({*scenarios_dir.rglob("*.yaml"), *scenarios_dir.rglob("*.yml")})
        print(f"检测到 {len(files)} 个场景文件：")
        for path in files[:20]:
            print(f"  - {path.relative_to(scenarios_dir)}")
        if len(files) > 20:
            print(f"  ... 其余 {len(files) - 20} 个场景未展开")
    else:
        print(f"未找到场景目录：{scenarios_dir}")
        logger.warning("SCENARIO_DIRECTORY_MISSING path=%s", scenarios_dir)
    print()
    print(f"启动与异常日志：{log_path}")
    print("出现问题时请分享该日志文件。")
    print()
    try:
        input("按 Enter 键关闭窗口...")
    except (EOFError, KeyboardInterrupt):
        pass
    return 0


def _redact_args(args: list[str]) -> list[str]:
    redacted: list[str] = []
    for index, value in enumerate(args):
        previous = args[index - 1] if index > 0 else ""
        if previous == "--set" and any(
            marker in value.lower() for marker in ("password", "token", "secret", "key")
        ):
            key = value.split("=", 1)[0]
            redacted.append(f"{key}=***")
        else:
            redacted.append(value)
    return redacted


def _run(args: argparse.Namespace) -> int:
    scenario = _load_with_profile(args.scenario, args.profile)
    engine = ScenarioEngine(
        scenario,
        reports_root=args.reports,
        overrides=args.set,
        dry_run=args.dry_run,
    )
    result = engine.run()
    print(f"Result: {result.status}")
    print(f"Report: {result.report_dir}")
    logging.getLogger("ScenarioRunner").info(
        "SCENARIO_RESULT name=%s status=%s report_dir=%s error=%s",
        result.scenario_name,
        result.status,
        result.report_dir,
        result.error or "-",
    )
    return 0 if result.status == "PASS" else 1


def _validate(args: argparse.Namespace) -> int:
    scenario = _load_with_profile(args.scenario, args.profile)
    resolver = VariableResolver(
        scenario.get("variables", {}),
        profile=scenario.get("_profile", {}),
        runtime={"run_id": "VALIDATE", "report_dir": "reports/VALIDATE"},
        overrides=args.set,
    )
    resolver.resolve(scenario.get("adapters", {}))
    resolver.resolve(scenario.get("setup", []))
    resolver.resolve(scenario.get("steps", []))
    resolver.resolve(scenario.get("assertions", []))
    resolver.resolve(scenario.get("teardown", []))
    print(
        f"VALID: {Path(args.scenario).resolve()} "
        f"(profile={args.profile}, variables={json.dumps(resolver.variables, ensure_ascii=False)})"
    )
    return 0


def _list(args: argparse.Namespace) -> int:
    root = Path(args.scenarios).resolve()
    if not root.is_dir():
        raise ScenarioValidationError(f"Scenario directory does not exist: {root}")
    files = sorted({*root.rglob("*.yaml"), *root.rglob("*.yml")})
    if not files:
        print(f"No YAML scenarios found under {root}")
        return 0
    invalid = 0
    for path in files:
        try:
            scenario = load_scenario(path)
            print(f"VALID  {path.relative_to(root)}  {scenario['name']}")
        except ScenarioRunnerError as error:
            invalid += 1
            print(f"INVALID {path.relative_to(root)}  {error}")
    return 1 if invalid else 0


def _doctor(args: argparse.Namespace) -> int:
    scenario = _load_with_profile(args.scenario, args.profile)
    resolver = VariableResolver(
        scenario.get("variables", {}),
        profile=scenario.get("_profile", {}),
        runtime={"run_id": "DOCTOR", "report_dir": "reports/DOCTOR"},
        overrides=args.set,
    )
    configs = resolver.resolve(scenario.get("adapters", {}))
    manager = AdapterManager(configs, run_dir=Path("reports/DOCTOR"), dry_run=False)
    checks: list[dict[str, str]] = []
    visited_endpoints: set[tuple[str, str | None]] = set()
    for adapter in manager.adapters.values():
        adb_path = getattr(adapter, "adb_path", None)
        if not adb_path:
            continue
        endpoint = (str(adb_path), getattr(adapter, "serial", None))
        if endpoint in visited_endpoints:
            continue
        visited_endpoints.add(endpoint)
        checks.extend(adapter.doctor())
    if not checks:
        print("No doctor checks are defined for this scenario")
        return 0
    for check in checks:
        print(f"{check['status']:<4} {check['name']}: {check['detail']}")
    return 0 if all(item["status"] == "PASS" for item in checks) else 1


def _testbridge(args: argparse.Namespace) -> int:
    report = run_test_bridge_check(
        adb_path=args.adb,
        serial=args.serial,
        package=args.package,
        component=args.component,
        timeout_seconds=args.timeout,
    )
    for line in report.lines:
        print(line)
    return 0 if report.passed else 1


def _add_scenario_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--scenario", required=True, help="Path to a YAML scenario")
    parser.add_argument("--profile", default="default", help="Scenario profile name")


def _load_with_profile(path: str, profile: str) -> dict[str, Any]:
    return apply_profile(load_scenario(path), profile)


if __name__ == "__main__":
    raise SystemExit(main())
