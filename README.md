# Automated YouTube Video Dubbing

A local Python CLI tool that downloads a YouTube video, transcribes and translates its speech into English using **Faster-Whisper**, generates English speech with **edge-tts**, synchronizes the clips to the original timeline, and merges them back with the original video via **FFmpeg**.

---

## Pipeline Overview

```text
YouTube URL
   │
   ▼
[1/6] yt-dlp         ──► Download source video (capped <=720p to save space)
   │
   ▼
[2/6] FFmpeg         ──► Extract 16 kHz mono WAV & split into 10-min chunks
   │
   ▼
[3/6] Faster-Whisper ──► Local CPU INT8 + VAD translation (task="translate") -> JSON
   │
   ▼
[4/6] edge-tts       ──► Generate English speech MP3 per segment (online service)
   │
   ▼
[5/6] pydub / FFmpeg ──► Place clips on original timeline (modest atempo if needed)
   │
   ▼
[6/6] FFmpeg         ──► Mux new AAC audio + copy original video (-c:v copy) -> outputs/
```

---

## Hardware & Whisper Design (8 GB RAM / 256 GB SSD)

This project is specifically tuned to run **30-minute** and **2-hour** videos on an **8 GB RAM / 256 GB SSD** laptop with limited free disk space:

- **Whisper Runtime**: `faster-whisper` (CTranslate2) on `cpu` with `compute_type="int8"` and `vad_filter=True` (Silero VAD skips silence/music).
- **Default Model**: `small` (~480 MB disk, ~1.0–1.5 GB RAM) — best balance of translation accuracy and CPU speed. `base` (~145 MB) and `tiny` (~75 MB) are supported as faster fallbacks.
- **Chunked Processing**: Audio is processed in 10-minute chunks with timestamps offset and saved to JSON after each chunk, allowing safe resume after interruptions and low memory usage.
- **Storage Discipline**:
  - Downloads are capped at `<=720p` by default to avoid multi-GB 1080p/4K files.
  - Video stream is copied (`-c:v copy`) instead of re-encoded.
  - Intermediate files in `work/` can be automatically cleaned up after `outputs/` is verified.

---

## Planned Project Structure

```text
Video Dubbing/
├── app/
│   ├── __init__.py
│   ├── main.py           # CLI entry point & 6-stage orchestration
│   ├── config.py         # Model, voice, chunk size, path & disk settings
│   ├── downloader.py     # yt-dlp download with resolution cap
│   ├── media.py          # FFmpeg audio extraction, chunking & final mux
│   ├── transcriber.py    # Faster-Whisper loading & chunked translation
│   ├── synthesizer.py    # edge-tts async speech generation with retries
│   ├── synchronizer.py   # Timeline placement & modest atempo adjustment
│   └── progress.py       # Stage logging & elapsed time reporting
├── docs/
│   └── BUILD_LOG.md      # What/why decisions, Whisper specs & build log
├── outputs/              # Final dubbed MP4s (gitignored)
├── work/                 # Intermediate chunks, JSON & clips (gitignored)
├── requirements.txt
├── .gitignore
└── README.md
```

---

## Prerequisites & Self-Contained Setup

Everything is installed **inside this project folder** (`.venv/`, `tools/ffmpeg/`, `models/`):

- **Python 3.11+** (verified: `Python 3.11.3`)
- **Virtual environment**: `.venv/`
- **FFmpeg & ffprobe**: Portable binaries in `tools/ffmpeg/bin/`
- **Whisper cache**: Stored locally in `models/` via `HF_HOME`
- **Target hardware**: Intel Core i3-1005G1 (2C/4T), 8 GB RAM, 21.63 GB free disk
- **Default source language**: Hindi (`--language hi`) -> English (`task="translate"`, `small`, `int8`, `beam_size=1`, `vad_filter=True`)

```bash
# Activate project venv (PowerShell)
.\.venv\Scripts\Activate.ps1

# Run dubbing
python -m app.main "YOUTUBE_URL"
```

---

## Planned CLI Usage

```bash
# Default run (small model, CPU int8, en-US-AriaNeural)
python -m app.main "YOUTUBE_URL"

# Custom Whisper model / voice / max video height
python -m app.main "YOUTUBE_URL" --model small --voice en-US-AriaNeural --max-height 720
```

---

## Testing & Verification Steps

All dependencies (`.venv/`, `yt-dlp`, `faster-whisper`, `edge-tts`, `pydub`, and `static-ffmpeg`) are already installed in this project. You only need `pip install -r requirements.txt` if you move to a fresh machine.

### 1. Verify Dependencies & CLI (Offline, ~2 seconds)
```powershell
# Activate the project virtual environment
.\.venv\Scripts\Activate.ps1

# Check CLI options
python -m app.main --help

# Verify all app imports and project-local FFmpeg/ffprobe binaries
python -c "from app.config import resolve_ffmpeg_binaries; import app.main; print('OK:', resolve_ffmpeg_binaries())"
```

### 2. Short Video End-to-End Test (1–2 min Hindi video)
Before running a 30-minute or 2-hour video on the i3-1005G1 CPU, test a 1–2 minute Hindi clip to download/cache the `small` Whisper model (~480 MB) and measure your CPU speed:
```powershell
python -m app.main "SHORT_HINDI_YOUTUBE_URL" --keep-work
```
Check `outputs/<title>_dubbed.mp4` (playback + English audio sync) and `outputs/<title>_report.json` (total time and stage breakdown).

### 3. Long Video Runs (30-min & 2-hour)
- Close browsers and memory-heavy apps so 8 GB RAM stays free for Whisper.
- Run without `--keep-work` so `work/` is automatically cleaned up after `outputs/` is verified:
```powershell
python -m app.main "LONG_HINDI_YOUTUBE_URL"
```
- If a run is interrupted, re-run the **exact same command**—completed downloads, audio chunks, chunk transcripts, TTS clips, and synchronized chunks in `work/` are automatically resumed.

---

## Important Limitations & Transparency

- **edge-tts is online**: While `faster-whisper` runs locally, `edge-tts` calls Microsoft's online TTS service.
- **Audio replacement**: The initial version replaces the entire original audio track (including background music/SFX) with the English dub.
- **CPU speed**: A 2-hour video on CPU can take a significant amount of time; always benchmark on a 2-minute clip first, then 30 minutes, then 2 hours.

---

## Documentation

See [docs/BUILD_LOG.md](file:///c:/Users/lenovo%20ideapad/Documents/Video%20Dubbing/docs/BUILD_LOG.md) for detailed component rationale, Whisper model benchmarks/trade-offs, disk budget estimates, and the running build log.
