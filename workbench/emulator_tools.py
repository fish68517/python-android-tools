from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


DEFAULT_AVD_HOME = Path(r"E:\AndroidCache\AVD")
DEFAULT_EMULATOR_PATH = DEFAULT_AVD_HOME / "emulator" / "emulator.exe"


@dataclass(frozen=True)
class AVDEnvironmentResult:
    target_home: Path
    source_home: Path | None
    migrated_items: int


def discover_emulator(
    configured_path: str,
    avd_home: Path | None = None,
) -> Path | None:
    candidates: list[Path] = []
    if configured_path:
        candidates.append(Path(configured_path))
    if avd_home is not None:
        candidates.append(avd_home / "emulator" / "emulator.exe")
    candidates.append(DEFAULT_EMULATOR_PATH)

    for env_name in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        value = os.environ.get(env_name, "").strip()
        if value:
            candidates.append(Path(value) / "emulator" / "emulator.exe")

    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    return None


def list_avds(emulator_path: Path, avd_home: Path | None = None) -> list[str]:
    if not emulator_path.is_file():
        return []
    env = os.environ.copy()
    if avd_home is not None:
        env["ANDROID_AVD_HOME"] = str(avd_home)
    result = subprocess.run(
        [str(emulator_path), "-list-avds"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=20,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        env=env,
    )
    if result.returncode != 0:
        return []
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def guess_avd_names(avd_names: list[str]) -> tuple[str, str]:
    aaos_keywords = ("automotive", "aaos", "car")
    preferred_aaos_names = ("automotive_API_33",)
    aaos_name = next((name for name in preferred_aaos_names if name in avd_names), "")
    if not aaos_name:
        aaos_name = next(
            (
                name
                for name in avd_names
                if any(keyword in name.lower() for keyword in aaos_keywords)
            ),
            "",
        )
    phone_name = next(
        (name for name in avd_names if name != aaos_name),
        "",
    )
    if not aaos_name and avd_names:
        aaos_name = avd_names[0]
    return aaos_name, phone_name


def apply_avd_environment(
    target_home: Path,
    source_home: Path | None = None,
) -> AVDEnvironmentResult:
    target_home = target_home.resolve()
    target_home.mkdir(parents=True, exist_ok=True)
    migrated_items = 0

    if source_home is not None:
        source_home = source_home.resolve()
        if source_home != target_home and source_home.exists():
            migrated_items = _copy_avd_contents(source_home, target_home)

    _rewrite_ini_paths(target_home)
    _set_user_env_var("ANDROID_AVD_HOME", str(target_home))
    os.environ["ANDROID_AVD_HOME"] = str(target_home)
    return AVDEnvironmentResult(target_home, source_home, migrated_items)


def launch_emulator(
    emulator_path: Path,
    avd_name: str,
    avd_home: Path,
) -> subprocess.Popen[str]:
    if not emulator_path.is_file():
        raise FileNotFoundError(f"找不到 emulator.exe：{emulator_path}")
    if not avd_name.strip():
        raise ValueError("缺少 AVD 名称")
    env = os.environ.copy()
    env["ANDROID_AVD_HOME"] = str(avd_home)
    return subprocess.Popen(
        [str(emulator_path), "-avd", avd_name.strip()],
        env=env,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )


def _copy_avd_contents(source_home: Path, target_home: Path) -> int:
    copied = 0
    for item in source_home.iterdir():
        destination = target_home / item.name
        if item.is_dir():
            if destination.exists():
                continue
            shutil.copytree(item, destination)
            copied += 1
        elif item.is_file():
            if destination.exists():
                continue
            shutil.copy2(item, destination)
            copied += 1
    return copied


def _rewrite_ini_paths(target_home: Path) -> None:
    for ini_path in target_home.glob("*.ini"):
        try:
            lines = ini_path.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        avd_dir = target_home / f"{ini_path.stem}.avd"
        rewritten: list[str] = []
        for line in lines:
            if line.startswith("path="):
                rewritten.append(f"path={avd_dir}")
            else:
                rewritten.append(line)
        ini_path.write_text("\n".join(rewritten) + "\n", encoding="utf-8")


def _set_user_env_var(name: str, value: str) -> None:
    command = (
        "$ErrorActionPreference='Stop'; "
        f"[Environment]::SetEnvironmentVariable('{name}', '{value}', 'User')"
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-Command", command],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=15,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        check=True,
    )
