"""YouTube video download and pre-flight disk checks."""

from __future__ import annotations

import json
import logging
import re
import shutil
from pathlib import Path
from typing import Any

import yt_dlp


def check_disk_space(target_path: Path, min_free_gb: float, logger: logging.Logger) -> float:
    """Verify sufficient free disk space; return free GB."""
    target_path.mkdir(parents=True, exist_ok=True)
    usage = shutil.disk_usage(target_path)
    free_gb = usage.free / (1024 ** 3)
    logger.info("Free disk space at %s: %.2f GB", target_path, free_gb)
    if free_gb < min_free_gb:
        raise RuntimeError(
            f"Insufficient disk space: {free_gb:.2f} GB free, minimum {min_free_gb:.2f} GB required."
        )
    return round(free_gb, 2)


def sanitize_filename(name: str) -> str:
    """Create a filesystem-safe stem from a video title."""
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", name).strip(" ._")
    return cleaned[:80] or "dubbed_video"


def download_video(
    url: str,
    job_dir: Path,
    ffmpeg_bin: str,
    max_height: int,
    logger: logging.Logger,
    cookies_from_browser: str | None = None,
    cookies_file: str | None = None,
) -> dict[str, Any]:
    """Download video capped at max_height MP4, resuming if metadata & file already exist."""
    meta_path = job_dir / "metadata.json"
    if meta_path.is_file():
        existing = json.loads(meta_path.read_text(encoding="utf-8"))
        video_file = Path(existing.get("video_path", ""))
        if video_file.is_file() and video_file.stat().st_size > 0:
            logger.info("Resuming with existing downloaded video: %s", video_file)
            return existing

    job_dir.mkdir(parents=True, exist_ok=True)
    format_spec = (
        f"bestvideo[height<={max_height}][ext=mp4]+bestaudio[ext=m4a]/"
        f"bestvideo[height<={max_height}]+bestaudio/"
        f"best[height<={max_height}][ext=mp4]/"
        f"best[height<={max_height}]/"
        f"bestvideo+bestaudio/best"
    )
    out_tmpl = str(job_dir / "source_%(id)s.%(ext)s")

    ydl_opts: dict[str, Any] = {
        "format": format_spec,
        "outtmpl": out_tmpl,
        "merge_output_format": "mp4",
        "ffmpeg_location": str(Path(ffmpeg_bin).parent),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
    }
    if cookies_from_browser:
        ydl_opts["cookiesfrombrowser"] = (cookies_from_browser,)
    if cookies_file:
        ydl_opts["cookiefile"] = cookies_file

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)
        downloaded_path = Path(ydl.prepare_filename(info))
        if downloaded_path.suffix.lower() != ".mp4":
            mp4_candidate = downloaded_path.with_suffix(".mp4")
            if mp4_candidate.is_file():
                downloaded_path = mp4_candidate

    if not downloaded_path.is_file() or downloaded_path.stat().st_size == 0:
        raise FileNotFoundError(f"Download failed or produced empty file: {downloaded_path}")

    metadata = {
        "url": url,
        "id": info.get("id", "video"),
        "title": info.get("title", "dubbed_video"),
        "duration": float(info.get("duration") or 0.0),
        "video_path": str(downloaded_path),
    }
    meta_path.write_text(json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8")
    logger.info("Downloaded '%s' (%.1fs) -> %s", metadata["title"], metadata["duration"], downloaded_path)
    return metadata
