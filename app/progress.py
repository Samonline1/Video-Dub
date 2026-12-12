"""Logging and stage timing utilities."""

from __future__ import annotations

import logging
import time
from pathlib import Path


def setup_logging(log_file: Path | None = None) -> logging.Logger:
    """Configure console + optional file logging."""
    logger = logging.getLogger("video_dubber")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", datefmt="%H:%M:%S")
    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    logger.addHandler(stream_handler)

    if log_file is not None:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)

    return logger


def format_duration(seconds: float) -> str:
    """Format seconds as HH:MM:SS."""
    total = max(0, int(round(seconds)))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


class StageTracker:
    """Tracks per-stage and total elapsed processing time."""

    def __init__(self, logger: logging.Logger, total_stages: int = 6) -> None:
        self.logger = logger
        self.total_stages = total_stages
        self.pipeline_start = time.perf_counter()
        self.stage_times: dict[str, float] = {}
        self._current_name: str | None = None
        self._current_start: float | None = None

    def start_stage(self, index: int, name: str) -> None:
        self._current_name = name
        self._current_start = time.perf_counter()
        print(f"\n[{index}/{self.total_stages}] {name}...")
        self.logger.info("Starting stage %d/%d: %s", index, self.total_stages, name)

    def end_stage(self) -> float:
        if self._current_name is None or self._current_start is None:
            return 0.0
        elapsed = time.perf_counter() - self._current_start
        self.stage_times[self._current_name] = round(elapsed, 2)
        self.logger.info("Finished '%s' in %s", self._current_name, format_duration(elapsed))
        self._current_name = None
        self._current_start = None
        return elapsed

    def total_elapsed(self) -> float:
        return round(time.perf_counter() - self.pipeline_start, 2)
