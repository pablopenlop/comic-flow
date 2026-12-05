#!/usr/bin/env python3
"""Convert a video to a continuously looping GIF in crossfade, boomerang, or normal mode."""

import argparse
import json
import math
import subprocess
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile
from zoneinfo import ZoneInfo

from caption_layout import CaptionLayout


FPS = 24
HALF_SECONDS = 3
FORWARD_FRAMES = FPS * HALF_SECONDS
CROSSFADE_FRAMES = 10
DEFAULT_MODE = "crossfade"
OUTPUT_DIRECTORY = Path(__file__).resolve().parent / "gif"
OUTPUT_TIMEZONE = ZoneInfo("Europe/Madrid")


def video_duration(source: Path) -> float:
    probe = subprocess.check_output(
        [
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=duration:format=duration",
            "-of", "json", str(source),
        ],
        text=True,
    )
    metadata = json.loads(probe)
    if not metadata.get("streams"):
        raise ValueError(f"No video stream found in {source}")
    for section in (metadata["streams"][0], metadata.get("format", {})):
        duration = section.get("duration")
        if duration and duration != "N/A":
            seconds = float(duration)
            if math.isfinite(seconds) and seconds > 0:
                return seconds
    raise ValueError(f"Could not determine the video duration of {source}")


def convert(
    source: Path, destination: Path, mode: str = DEFAULT_MODE,
    caption: CaptionLayout | None = None, crossfade_seconds: float | None = None,
) -> None:
    duration = video_duration(source)
    if mode == "boomerang":
        speed = HALF_SECONDS / duration
        forward_frames = FORWARD_FRAMES
        cycle_frames = 2 * forward_frames - 2
        cycle_centiseconds = 2 * HALF_SECONDS * 100
        # Drop both endpoints from the reverse leg so each appears once.
        loop_filters = (
            "split[forward][backward];"
            f"[backward]reverse,trim=start_frame=1:end_frame={forward_frames - 1},"
            "setpts=PTS-STARTPTS[return];"
            "[forward][return]concat=n=2:v=1:a=0"
        )
    elif mode == "crossfade":
        speed = crossfade_seconds / duration if crossfade_seconds is not None else 1
        forward_frames = round((crossfade_seconds if crossfade_seconds is not None else duration) * FPS)
        if forward_frames <= 2 * CROSSFADE_FRAMES:
            raise ValueError(f"Crossfade needs at least {2 * CROSSFADE_FRAMES + 1} frames at {FPS} fps.")
        cycle_frames = forward_frames - CROSSFADE_FRAMES
        cycle_centiseconds = round(cycle_frames * 100 / FPS)
        mix = f"min(1,T*{FPS}/{CROSSFADE_FRAMES - 1})"
        # Start after the opening frames so the blended ending leads into the start.
        loop_filters = (
            "split=3[body][tail][head];"
            f"[body]trim=start_frame={CROSSFADE_FRAMES}:end_frame={cycle_frames},setpts=PTS-STARTPTS[middle];"
            f"[tail]trim=start_frame={cycle_frames},setpts=PTS-STARTPTS[ending];"
            f"[head]trim=end_frame={CROSSFADE_FRAMES},setpts=PTS-STARTPTS[opening];"
            f"[ending][opening]blend=all_expr='A*(1-{mix})+B*{mix}':shortest=1[overlap];"
            "[middle][overlap]concat=n=2:v=1:a=0"
        )
    elif mode == "normal":
        speed = 1
        forward_frames = max(1, round(duration * FPS))
        cycle_frames = forward_frames
        cycle_centiseconds = round(cycle_frames * 100 / FPS)
        loop_filters = "null"
    else:
        raise ValueError(f"Unknown loop mode: {mode}")

    # Pad any shortfall caused by rounding the sampled clip at EOF.
    video = (
        f"[0:v]settb=AVTB,setpts=(PTS-STARTPTS)*{speed:.12g},fps={FPS},"
        f"tpad=stop_mode=clone:stop={forward_frames},trim=end_frame={forward_frames},"
        f"{loop_filters},settb=1/100,"
        f"setpts=round(N*{cycle_centiseconds}/{cycle_frames})"
    )
    inputs = ["-i", str(source)]
    dither = "sierra2_4a"
    if caption:
        inputs.extend(["-i", str(caption.overlay)])
        margin = caption.margin
        video += (
            f",format=rgb24,pad=iw:{caption.canvas_height}:0:{caption.video_top}:white[art];"
            "[art][1:v]overlay=format=rgb,"
            f"crop={caption.width}:{caption.height}:{caption.left}:{caption.top}:exact=1,"
            f"pad=iw+{2 * margin}:ih+{2 * margin}:{margin}:{margin}:white"
        )
        # A fixed dither pattern keeps the lesson band stable as the artwork moves.
        dither = "bayer:bayer_scale=3"
    if destination.suffix.lower() == ".mov":
        frame_rate = f"{cycle_frames * 100}/{cycle_centiseconds}"
        filters = (
            f"{video},settb={cycle_centiseconds}/{cycle_frames * 100},setpts=N,"
            "format=rgb24,pad=ceil(iw/2)*2:ceil(ih/2)*2:0:0:white,"
            "scale=iw:ih:out_color_matrix=bt709,format=yuv420p[out]"
        )
        subprocess.run(
            [
                "ffmpeg", "-v", "error", "-n", *inputs,
                "-filter_complex", filters, "-map", "[out]", "-an", "-r", frame_rate,
                "-c:v", "libx264", "-crf", "16", "-colorspace", "bt709",
                "-color_primaries", "bt709", "-color_trc", "bt709",
                "-movflags", "+faststart", str(destination),
            ],
            check=True,
        )
        return
    filters = (
        f"{video},"
        "split[frames][colors];"
        "[colors]palettegen=stats_mode=full[palette];"
        f"[frames][palette]paletteuse=dither={dither}[out]"
    )
    final_delay = cycle_centiseconds - round(
        (cycle_frames - 1) * cycle_centiseconds / cycle_frames
    )
    subprocess.run(
        [
            "ffmpeg", "-v", "error", "-n", *inputs,
            "-filter_complex", filters, "-map", "[out]",
            "-fps_mode", "passthrough", "-enc_time_base", "1:100",
            "-loop", "0", "-final_delay", str(final_delay), str(destination),
        ],
        check=True,
    )


def convert_comic(
    source: Path, destinations: list[Path], mode: str, run: Path, dialogue_font: Path | None = None,
    margin: int | None = None, crossfade_seconds: float | None = None, *, quote_font: Path | None = None,
) -> None:
    from caption_overlay import make_caption_overlay

    size = subprocess.check_output(
        [
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=width,height", "-of", "csv=p=0:s=x", str(source),
        ],
        text=True,
    ).strip()
    width, height = map(int, size.split("x"))
    with TemporaryDirectory() as temporary:
        overlay = Path(temporary) / "caption.png"
        regions = source.with_suffix(".captions.json")
        layout = make_caption_overlay(
            run, width, height, overlay, dialogue_font, margin,
            regions_path=regions if regions.is_file() else None, quote_font=quote_font,
        )
        for destination in destinations:
            convert(source, destination, mode, layout, crossfade_seconds)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Input video")
    parser.add_argument(
        "destination", nargs="?", type=Path,
        help="Output path (defaults to a timestamped file in gif/ next to this script)",
    )
    parser.add_argument(
        "--mode", choices=("crossfade", "boomerang", "normal"), default=DEFAULT_MODE,
        help="Loop style (default: crossfade)",
    )
    parser.add_argument("--comic-run", type=Path, help="Comic Flow run folder for dialogue and the lesson caption")
    parser.add_argument("--format", choices=("gif", "mov", "both"), help="Output format (defaults to GIF)")
    parser.add_argument("--dialogue-font", type=Path, help="Custom OTF, TTF, or single-font ZIP for speech bubbles")
    parser.add_argument("--quote-font", type=Path, help="Redraw quote captions with this OTF or TTF font")
    parser.add_argument("--margin", type=int, help="White border size in pixels for a captioned export")
    parser.add_argument("--crossfade-seconds", type=float, help="Fit the full source to this length before the overlap")
    args = parser.parse_args()
    if args.dialogue_font and not args.comic_run:
        parser.error("--dialogue-font requires --comic-run")
    if args.quote_font and not args.comic_run:
        parser.error("--quote-font requires --comic-run")
    if args.margin is not None and (not args.comic_run or args.margin < 0):
        parser.error("--margin requires --comic-run and a nonnegative pixel count")
    if args.crossfade_seconds is not None and (
        args.mode != "crossfade" or not math.isfinite(args.crossfade_seconds) or args.crossfade_seconds <= 0
    ):
        parser.error("--crossfade-seconds requires crossfade mode and a positive duration")
    try:
        destination = args.destination
        if destination is None:
            OUTPUT_DIRECTORY.mkdir(parents=True, exist_ok=True)
            timestamp = datetime.now(OUTPUT_TIMEZONE).strftime("%Y%m%d-%H%M%S-%f")
            captioned = "-captioned" if args.comic_run else ""
            extension = "mov" if args.format == "mov" else "gif"
            destination = OUTPUT_DIRECTORY / f"{args.source.stem}-{args.mode}{captioned}-{timestamp}.{extension}"
        destinations = (
            [destination.with_suffix(".gif"), destination.with_suffix(".mov")]
            if args.format == "both" else
            [destination.with_suffix(f".{args.format}") if args.format else destination]
        )
        for path in destinations:
            if path.exists():
                raise FileExistsError(f"Output already exists: {path}")
        source = args.source.resolve()
        destinations = [path.resolve() for path in destinations]
        with TemporaryDirectory(dir=destinations[0].parent) as temporary:
            staged = [Path(temporary) / path.name for path in destinations]
            if args.comic_run:
                convert_comic(
                    source, staged, args.mode, args.comic_run.resolve(), args.dialogue_font,
                    args.margin, args.crossfade_seconds, quote_font=args.quote_font,
                )
            else:
                for path in staged:
                    convert(source, path, args.mode, crossfade_seconds=args.crossfade_seconds)
            saved = []
            try:
                for path, rendered in zip(destinations, staged):
                    path.hardlink_to(rendered)
                    saved.append(path)
            except OSError:
                for path in saved:
                    path.unlink(missing_ok=True)
                raise
    except (BadZipFile, ImportError, OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{error}\n")
    for path in destinations:
        print(path)


if __name__ == "__main__":
    main()
