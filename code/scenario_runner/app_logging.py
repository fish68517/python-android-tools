from __future__ import annotations

import logging
import os
import sys
import tempfile
from logging.handlers import RotatingFileHandler
from pathlib import Path


LOGGER_NAME = "ScenarioRunner"


def resolve_app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def configure_app_logging(
    app_dir: Path | None = None,
    *,
    log_filename: str = "ScenarioRunner.log",
) -> tuple[logging.Logger, Path]:
    base_dir = (app_dir or resolve_app_dir()).resolve()
    candidates = [
        base_dir / "logs",
        Path(os.environ.get("LOCALAPPDATA", tempfile.gettempdir()))
        / "CanTestRunner"
        / "logs",
    ]
    log_dir: Path | None = None
    last_error: OSError | None = None
    for candidate in candidates:
        try:
            candidate.mkdir(parents=True, exist_ok=True)
            probe = candidate / ".write_probe"
            probe.touch(exist_ok=True)
            probe.unlink(missing_ok=True)
            log_dir = candidate
            break
        except OSError as error:
            last_error = error
    if log_dir is None:
        raise OSError(f"Cannot create ScenarioRunner log directory: {last_error}")

    log_path = log_dir / Path(log_filename).name
    logger_name = LOGGER_NAME if log_filename == "ScenarioRunner.log" else f"{LOGGER_NAME}.{log_filename}"
    logger = logging.getLogger(logger_name)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    for handler in list(logger.handlers):
        handler.close()
        logger.removeHandler(handler)

    handler = RotatingFileHandler(
        log_path,
        maxBytes=2 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    handler.setFormatter(
        logging.Formatter(
            fmt="%(asctime)s.%(msecs)03d %(levelname)s %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
    )
    logger.addHandler(handler)
    return logger, log_path


def close_app_logging(logger: logging.Logger) -> None:
    for handler in list(logger.handlers):
        try:
            handler.flush()
        finally:
            handler.close()
            logger.removeHandler(handler)
