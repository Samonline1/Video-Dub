"""CLI entry point and 6-stage orchestration for Automated YouTube Video Dubbing."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from pathlib import Path

from app.config import OUTPUTS_DIR, WORK_DIR, DubbingConfig, resolve_ffmpeg_binaries
from app.downloader import check_disk_space, download_video, sanitize_filename
from app.media import extract_audio_chunks, mux_video_and_audio
from app.progress import StageTracker, format_duration, setup_logging
from app.synthesizer import synthesize_segments
from app.synchronizer import synchronize_chunks
from app.transcriber import transcribe_and_translate_chunks


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.main",
        description="Download a YouTube video and dub its speech into English locally.",
    )
    parser.add_argument("url", help="YouTube video URL")
    parser.add_argument("--model", default="small", choices=["tiny", "base", "small", "medium"], help="Whisper model")
    parser.add_argument("--voice", default="en-US-AriaNeural", help="edge-tts English voice")
    parser.add_argument(
        "--language",
        default="hi",
        help="Source language code (e.g. 'hi' for Hindi, or 'auto' for auto-detect)",
    )
    parser.add_argument("--max-height", type=int, default=720, help="Max downloaded video height (default: 720)")
    parser.add_argument("--chunk-minutes", type=int, default=10, help="Audio chunk length in minutes (default: 10)")
    parser.add_argument("--beam-size", type=int, default=1, help="Whisper beam size (default: 1 for i3 CPU speed)")
    parser.add_argument("--cpu-threads", type=int, default=4, help="CPU threads for Faster-Whisper (default: 4)")
    parser.add_argument("--keep-work", action="store_true", help="Keep intermediate files in work/ after completion")
    parser.add_argument("--output-name", default=None, help="Optional custom output filename stem")
    parser.add_argument(
        "--cookies-from-browser",
        default=None,
        help="Browser name to read YouTube cookies from (e.g. chrome, edge, firefox)",
    )
    parser.add_argument("--cookies", default=None, help="Path to a Netscape-format cookies.txt file for yt-dlp")
    return parser


def run_pipeline(cfg: DubbingConfig) -> Path:
    job_hash = hashlib.sha1(cfg.url.encode("utf-8")).hexdigest()[:10]
    job_dir = WORK_DIR / f"job_{job_hash}"
    job_dir.mkdir(parents=True, exist_ok=True)

    logger = setup_logging(job_dir / "pipeline.log")
    tracker = StageTracker(logger=logger, total_stages=6)

    ffmpeg_bin, ffprobe_bin = resolve_ffmpeg_binaries()
    free_gb = check_disk_space(WORK_DIR, cfg.min_free_gb, logger)

    # [1/6] Download video
    tracker.start_stage(1, "Downloading video")
    metadata = download_video(
        cfg.url,
        job_dir,
        ffmpeg_bin,
        cfg.max_height,
        logger,
        cookies_from_browser=cfg.cookies_from_browser,
        cookies_file=cfg.cookies_file,
    )
    video_path = Path(metadata["video_path"])
    tracker.end_stage()

    # [2/6] Extract audio chunks
    tracker.start_stage(2, "Extracting audio chunks")
    chunks = extract_audio_chunks(
        video_path=video_path,
        chunks_dir=job_dir / "chunks",
        chunk_duration_sec=cfg.chunk_duration_sec,
        ffmpeg_bin=ffmpeg_bin,
        ffprobe_bin=ffprobe_bin,
        logger=logger,
    )
    tracker.end_stage()

    # [3/6] Transcribe and translate speech
    tracker.start_stage(3, "Transcribing and translating speech")
    segments = transcribe_and_translate_chunks(
        chunks=chunks,
        transcripts_dir=job_dir / "transcripts",
        model_size=cfg.model_size,
        device=cfg.device,
        compute_type=cfg.compute_type,
        cpu_threads=cfg.cpu_threads,
        beam_size=cfg.beam_size,
        vad_filter=cfg.vad_filter,
        language=cfg.language,
        logger=logger,
    )
    tracker.end_stage()

    # [4/6] Generate English speech
    tracker.start_stage(4, "Generating English speech")
    tts_segments = synthesize_segments(
        segments=segments,
        clips_dir=job_dir / "clips",
        voice=cfg.voice,
        ffprobe_bin=ffprobe_bin,
        logger=logger,
    )
    tracker.end_stage()

    # [5/6] Synchronize audio
    tracker.start_stage(5, "Synchronizing audio")
    dubbed_audio_path = synchronize_chunks(
        chunks=chunks,
        tts_segments=tts_segments,
        sync_dir=job_dir / "sync",
        max_atempo=cfg.max_atempo,
        ffmpeg_bin=ffmpeg_bin,
        logger=logger,
    )
    tracker.end_stage()

    # [6/6] Merge final video
    tracker.start_stage(6, "Merging final video")
    stem = sanitize_filename(cfg.output_name or metadata["title"])
    output_path = OUTPUTS_DIR / f"{stem}_dubbed.mp4"
    mux_video_and_audio(video_path, dubbed_audio_path, output_path, ffmpeg_bin, logger)
    tracker.end_stage()

    total_sec = tracker.total_elapsed()
    report = {
        "url": cfg.url,
        "title": metadata["title"],
        "source_duration_sec": metadata["duration"],
        "output_path": str(output_path),
        "model": cfg.model_size,
        "compute_type": cfg.compute_type,
        "beam_size": cfg.beam_size,
        "language": cfg.language,
        "voice": cfg.voice,
        "segment_count": len(tts_segments),
        "initial_free_gb": free_gb,
        "stage_times_sec": tracker.stage_times,
        "total_time_sec": total_sec,
        "total_time_hms": format_duration(total_sec),
    }
    report_path = OUTPUTS_DIR / f"{stem}_report.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    if not cfg.keep_work:
        shutil.rmtree(job_dir, ignore_errors=True)
        logger.info("Cleaned up intermediate work directory: %s", job_dir)

    print(f"\nCompleted: {output_path}")
    print(f"Report:    {report_path}")
    print(f"Total processing time: {format_duration(total_sec)}")
    return output_path


def main() -> None:
    args = build_parser().parse_args()
    cfg = DubbingConfig(
        url=args.url,
        model_size=args.model,
        voice=args.voice,
        language=None if args.language == "auto" else args.language,
        max_height=args.max_height,
        chunk_duration_sec=args.chunk_minutes * 60,
        beam_size=args.beam_size,
        cpu_threads=args.cpu_threads,
        keep_work=args.keep_work,
        output_name=args.output_name,
        cookies_from_browser=args.cookies_from_browser,
        cookies_file=args.cookies,
    )
    run_pipeline(cfg)


if __name__ == "__main__":
    main()
