"""Configuration, project-local paths, and FFmpeg binary resolution."""

from __future__ import annotations

import os
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUTS_DIR = PROJECT_ROOT / "outputs"
WORK_DIR = PROJECT_ROOT / "work"
MODELS_DIR = PROJECT_ROOT / "models"
TOOLS_DIR = PROJECT_ROOT / "tools"
FFMPEG_LOCAL_BIN = TOOLS_DIR / "ffmpeg" / "bin"

# Ensure project-local .venv/Scripts (e.g. deno.exe for yt-dlp EJS) is on PATH.
_venv_scripts = str(Path(sys.executable).parent)
if _venv_scripts not in os.environ.get("PATH", ""):
    os.environ["PATH"] = _venv_scripts + os.pathsep + os.environ.get("PATH", "")

# Keep HuggingFace / Faster-Whisper model weights self-contained inside the project.
os.environ.setdefault("HF_HOME", str(MODELS_DIR))
# Avoid hf-xet CAS CDN failures and Windows symlink warnings during model download.
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

# Add project-local static-ffmpeg to PATH before pydub is imported.
try:
    import static_ffmpeg as _static_ffmpeg

    _static_ffmpeg.add_paths()
except Exception:  # noqa: BLE001
    pass


def resolve_ffmpeg_binaries() -> tuple[str, str]:
    """Return (ffmpeg_path, ffprobe_path), preferring project-local binaries."""
    candidates_ffmpeg = [
        FFMPEG_LOCAL_BIN / "ffmpeg.exe",
        FFMPEG_LOCAL_BIN / "ffmpeg",
        TOOLS_DIR / "ffmpeg" / "ffmpeg.exe",
    ]
    candidates_ffprobe = [
        FFMPEG_LOCAL_BIN / "ffprobe.exe",
        FFMPEG_LOCAL_BIN / "ffprobe",
        TOOLS_DIR / "ffmpeg" / "ffprobe.exe",
    ]

    ffmpeg_bin = next((str(p) for p in candidates_ffmpeg if p.is_file()), None)
    ffprobe_bin = next((str(p) for p in candidates_ffprobe if p.is_file()), None)

    if not ffmpeg_bin or not ffprobe_bin:
        try:
            import static_ffmpeg

            static_ffmpeg.add_paths()
        except ImportError:
            pass
        ffmpeg_bin = ffmpeg_bin or shutil.which("ffmpeg")
        ffprobe_bin = ffprobe_bin or shutil.which("ffprobe")

    if not ffmpeg_bin or not ffprobe_bin:
        raise FileNotFoundError(
            "FFmpeg and/or ffprobe not found. Expected them in 'tools/ffmpeg/bin/', static-ffmpeg, or PATH."
        )
    return ffmpeg_bin, ffprobe_bin


@dataclass
class DubbingConfig:
    """Runtime configuration tuned for 8 GB RAM, i3-1005G1 CPU, and low disk space."""

    url: str
    model_size: str = "small"
    device: str = "cpu"
    compute_type: str = "int8"
    cpu_threads: int = 4
    beam_size: int = 1
    vad_filter: bool = True
    language: str | None = "hi"
    voice: str = "en-US-AriaNeural"
    chunk_duration_sec: int = 600  # 10-minute chunks
    max_height: int = 720
    min_free_gb: float = 3.5
    max_atempo: float = 1.25
    keep_work: bool = False
    output_name: str | None = None
    cookies_from_browser: str | None = None
    cookies_file: str | None = None
