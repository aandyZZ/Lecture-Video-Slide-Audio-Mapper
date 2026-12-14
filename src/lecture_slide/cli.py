"""Local slide detection command and audit report."""

import argparse
from contextlib import contextmanager
import hashlib
import json
import math
from pathlib import Path
import sys
from time import perf_counter

import av
import cv2
import pymupdf

from .assignment import assign
from .export import LAYOUT_DEFAULTS, LayoutOptions, export_pdf, timestamp
from .matching import Matcher, assemble, recover_reveals, select_sample
from .media import prepare_frame, read_pages, video_frames
from .speech import recognize
from .transcript import align


def rectangle(value):
    try:
        coords = tuple(map(int, value.split(",")))
        if len(coords) == 4:
            return coords
    except ValueError:
        pass
    raise argparse.ArgumentTypeError("Use X,Y,WIDTH,HEIGHT in video pixels.")


def report(intervals, page_count):
    lines = [
        "# Slide audit", "",
        "Jump to an audit timestamp in the original recording to check which slide is visible.", "",
        "| Start | End | Slide | Audit timestamp | Evidence |",
        "| --- | --- | --- | --- | --- |",
    ]
    seen = set()
    for interval in intervals:
        page = interval["pdf_page_index"]
        label, audit = "Unmatched", "—"
        if page is not None:
            seen.add(page)
            label, audit = str(page + 1), timestamp(interval["audit_seconds"])
        evidence = "Includes partial reveal" if interval["partial_reveal_sample_count"] else ""
        lines.append(f"| {timestamp(interval['start_seconds'])} | "
                     f"{timestamp(interval['end_seconds'])} | {label} | {audit} | {evidence} |")
    missing = ", ".join(str(page + 1) for page in range(page_count) if page not in seen)
    return "\n".join([*lines, "", f"Deck pages without a match in this window: {missing or 'none'}.", ""])


def detect(args, cancel_check=None):
    for path, extension in ((args.video, ".mp4"), (args.slides, ".pdf")):
        if not path.is_file() or path.suffix.lower() != extension:
            raise ValueError(f"Choose an existing {extension} file. Received {path}.")
    values = [args.start, args.sample_every, args.min_score, args.min_margin]
    if args.duration is not None:
        values.append(args.duration)
    if not all(map(math.isfinite, values)):
        raise ValueError("Timing and score settings must be finite numbers.")
    if args.start < 0 or args.sample_every <= 0 or (args.duration is not None and args.duration <= 0):
        raise ValueError("Start must be nonnegative. Duration and sampling interval must be positive.")
    if not (0 <= args.min_score <= 1 and 0 < args.min_margin <= 2):
        raise ValueError("Minimum score must be 0–1 and margin must be greater than 0 and at most 2.")

    with reserve_output(args.output_dir):
        run(args, cancel_check)


@contextmanager
def reserve_output(output):
    output.mkdir(parents=True, exist_ok=True)
    lock = output / ".lecture-slide.lock"
    try:
        lock.touch(exist_ok=False)
    except FileExistsError:
        raise ValueError("Output directory is in use. Choose a new directory.") from None

    try:
        if any(path != lock for path in output.iterdir()):
            raise ValueError("Output directory must be empty. Choose a new directory.")
        yield
    finally:
        lock.unlink()


def write_output(output, name, content):
    temporary = output / f".{name}.tmp"
    temporary.write_text(content, encoding="utf-8")
    temporary.replace(output / name)


def run(args, cancel_check):
    output = args.output_dir
    started = perf_counter()
    samples, diagnostics = [], []
    partial_candidates = {}
    partial_min_score = max(0.75, args.min_score)
    partial_min_margin = max(0.08, args.min_margin)
    matcher = None
    print("Reading video and slide deck…", file=sys.stderr)
    with av.open(str(args.video)) as container:
        if not container.streams.video:
            raise ValueError("The MP4 contains no video stream.")
        stream = container.streams.video[0]
        length = (float(stream.duration * stream.time_base) if stream.duration is not None
                  else (container.duration or 0) / av.time_base)
        end = length if args.duration is None else min(length, args.start + args.duration)
        if end <= args.start:
            raise ValueError("The MP4 duration is unavailable or the excerpt starts beyond its end.")
        for seconds, frame in video_frames(container, stream, args.start, end, args.sample_every):
            if cancel_check:
                cancel_check()
            raster, visible = prepare_frame(frame, args.crop, args.mask)
            if matcher is None:
                pages, bounds = read_pages(args.slides, raster.shape, args.pdf_crop)
                matcher = Matcher(pages, visible & bounds)
                if args.debug:
                    (output / "debug").mkdir()
                print(f"Matching frames against {len(pages)} slides…", file=sys.stderr)
            scores = matcher.scores(raster)
            sample = select_sample(seconds, scores, args.min_score, args.min_margin)
            samples.append(sample)
            partial_scores = matcher.partial_scores(raster) if sample.page is None else []
            if partial_scores:
                candidate = select_sample(seconds, partial_scores, partial_min_score, partial_min_margin)
                if candidate.page is not None:
                    partial_candidates[len(samples) - 1] = candidate
            if args.debug:
                diagnostics.append({"seconds": seconds, "scores_in_deck_order": scores,
                                    "partial_scores_in_deck_order": partial_scores})
                encoded, png = cv2.imencode(".png", (raster * 255).astype("uint8"))
                if not encoded:
                    raise ValueError("Could not encode a debug frame.")
                (output / "debug" / f"frame-{len(samples):05}.png").write_bytes(png.tobytes())
            if len(samples) % 30 == 0:
                print(f"Checked {len(samples)} frames through {timestamp(seconds)}.", file=sys.stderr)
    if matcher is None:
        raise ValueError("No frames were decoded in the requested time window.")

    intervals = assemble(recover_reveals(samples, partial_candidates), args.start, end)
    timeline = {
        "schema_version": "0.1",
        "source_files": {"video": args.video.name, "slides": args.slides.name},
        "page_count": len(pages),
        "start_seconds": args.start,
        "end_seconds": end,
        "settings": {"sample_every_seconds": args.sample_every, "crop": args.crop,
                     "pdf_crop_points": args.pdf_crop, "masks": args.mask,
                     "matcher": "ssim", "minimum_score": args.min_score, "minimum_margin": args.min_margin,
                     "partial_minimum_score": partial_min_score, "partial_minimum_margin": partial_min_margin},
        "slide_intervals": intervals,
    }
    if args.debug:
        (output / "debug" / "scores.json").write_text(json.dumps(diagnostics, indent=2), encoding="utf-8")
    for name, content in (("slide_report.md", report(intervals, len(pages))),
                          ("slide_timeline.json", json.dumps(timeline, indent=2, allow_nan=False) + "\n")):
        write_output(output, name, content)
    print(f"Wrote {len(intervals)} intervals from {len(samples)} frames "
          f"in {perf_counter() - started:.1f}s to {output}.")


def align_transcript(args, cancel_check=None):
    started = perf_counter()
    for path, extension in ((args.video, ".mp4"), (args.transcript, ".txt")):
        if not path.is_file() or path.suffix.lower() != extension:
            raise ValueError(f"Choose an existing {extension} file. Received {path}.")
    if args.duration is not None and (not math.isfinite(args.duration) or args.duration <= 0):
        raise ValueError("Duration must be a finite positive number.")
    raw = args.transcript.read_bytes()
    source = raw.decode("utf-8")
    if not source.strip():
        raise ValueError("The transcript file is empty.")
    with reserve_output(args.output_dir):
        print("Recognizing speech locally to estimate passage times…", file=sys.stderr)
        words = recognize(args.video, args.model_dir, args.language, args.duration, cancel_check)
        if not words:
            print("No speech timestamps recovered. Passages will be marked unaligned.", file=sys.stderr)
        segments = align(source, words)
        if cancel_check:
            cancel_check()
        result = {
            "schema_version": "0.1",
            "source_files": {"video": args.video.name, "transcript": args.transcript.name},
            "source_transcript_sha256": hashlib.sha256(raw).hexdigest(),
            "source_character_count": len(source),
            "settings": {"backend": "faster-whisper", "model": args.model_dir.name,
                         "language": args.language, "max_seconds": args.duration},
            "transcript_segments": segments,
        }
        write_output(args.output_dir, "transcript_timeline.json",
                     json.dumps(result, indent=2, allow_nan=False) + "\n")
    aligned = sum(segment["alignment_status"] == "aligned" for segment in segments)
    print(f"Estimated times for {aligned} of {len(segments)} passages in "
          f"{perf_counter() - started:.1f}s. Results in {args.output_dir}.")


def build_pdf(args, cancel_check=None):
    defaults = LAYOUT_DEFAULTS[args.layout]
    options = LayoutOptions(
        defaults.slide_percent if args.slide_percent is None else args.slide_percent,
        defaults.font_size if args.notes_font_size is None else args.notes_font_size,
    )
    slides = json.loads(args.slide_timeline.read_text(encoding="utf-8"))
    transcript = json.loads(args.transcript_timeline.read_text(encoding="utf-8"))
    if slides["schema_version"] != "0.1" or transcript["schema_version"] != "0.1":
        raise ValueError("Regenerate both timelines with this version of LectureSlide.")
    if slides["source_files"]["slides"] != args.slides.name:
        raise ValueError("Choose the slide PDF used to create the slide timeline.")
    raw = args.transcript.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != transcript["source_transcript_sha256"]:
        raise ValueError("The transcript changed after alignment. Run alignment again.")
    source = raw.decode("utf-8")
    if len(source) != transcript["source_character_count"]:
        raise ValueError("The transcript timeline has an invalid source character count.")
    corrections = None
    if args.corrections:
        recorded = json.loads(args.corrections.read_text(encoding="utf-8"))
        if recorded["source_transcript_sha256"] != digest:
            raise ValueError("The corrections were created for a different transcript.")
        corrections = recorded["slide_numbers"]
    rows = assign(slides, transcript, corrections)
    segments = transcript["transcript_segments"]
    audit = ["LectureSlide study PDF audit", "",
             "Times refer to the original recording. Review flags mark passages to spot-check.", ""]
    for segment, row in zip(segments, rows, strict=True):
        start = segment["start_seconds"]
        page = row["pdf_page_index"]
        when = timestamp(start) if start is not None else "No timestamp"
        destination = f"Slide {page + 1}" if page is not None else "Unmatched appendix"
        review = ", ".join(flag.replace("_", " ") for flag in row["review_flags"])
        audit.extend([f"{segment['segment_id']} | {when} | {destination}"
                      + (f" | {review}" if review else ""),
                      source[segment["source_start_char"]:segment["source_end_char"]].strip(), ""])
    output = args.output_dir
    with reserve_output(output):
        temporary = output / ".study.pdf.tmp"
        try:
            export_pdf(args.slides, temporary, source, segments, rows, slides["page_count"],
                       cancel_check, layout=args.layout, options=options)
            write_output(output, "study_audit.txt", "\n".join(audit))
            write_output(output, "alignment.json", json.dumps({
                "schema_version": "0.1",
                "source_files": slides["source_files"] | transcript["source_files"],
                "source_transcript_sha256": digest,
                "source_character_count": len(source),
                "slide_intervals": slides["slide_intervals"],
                "transcript_segments": segments,
                "assignments": rows,
            }, indent=2, allow_nan=False) + "\n")
            temporary.replace(output / "study.pdf")
        finally:
            temporary.unlink(missing_ok=True)
    unmatched = sum(row["status"] == "unmatched" for row in rows)
    print(f"Wrote {output / 'study.pdf'}. {unmatched} of {len(rows)} passages are in the unmatched appendix.")


def main():
    parser = argparse.ArgumentParser(description="Build a timeline for a lecture recording.")
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("detect-slides")
    command.set_defaults(handler=detect)
    command.add_argument("--video", required=True, type=Path)
    command.add_argument("--slides", required=True, type=Path)
    command.add_argument("--output-dir", required=True, type=Path)
    command.add_argument("--sample-every", type=float, default=2, metavar="SECONDS")
    command.add_argument("--start", type=float, default=0, metavar="SECONDS")
    command.add_argument("--duration", type=float, metavar="SECONDS")
    command.add_argument("--crop", type=rectangle)
    command.add_argument("--pdf-crop", type=rectangle, metavar="X,Y,WIDTH,HEIGHT",
                         help="Crop printed PDF margins in points from the top-left.")
    command.add_argument("--mask", type=rectangle, action="append", default=[])
    command.add_argument("--min-score", type=float, default=0.72)
    command.add_argument("--min-margin", type=float, default=0.015)
    command.add_argument("--debug", action="store_true")
    command = commands.add_parser("align-transcript")
    command.set_defaults(handler=align_transcript)
    command.add_argument("--video", required=True, type=Path)
    command.add_argument("--transcript", required=True, type=Path)
    command.add_argument("--model-dir", required=True, type=Path)
    command.add_argument("--output-dir", required=True, type=Path)
    command.add_argument("--language", default="en")
    command.add_argument("--duration", type=float, metavar="SECONDS")
    command = commands.add_parser("export-pdf")
    command.set_defaults(handler=build_pdf)
    command.add_argument("--slides", required=True, type=Path)
    command.add_argument("--transcript", required=True, type=Path)
    command.add_argument("--slide-timeline", required=True, type=Path)
    command.add_argument("--transcript-timeline", required=True, type=Path)
    command.add_argument("--output-dir", required=True, type=Path)
    command.add_argument("--corrections", type=Path)
    command.add_argument("--layout", choices=("separate", "combined"), default="separate",
                         help="Place notes on a separate page or directly below the slide.")
    command.add_argument("--slide-percent", type=int, help="Slide scale as a percentage.")
    command.add_argument("--notes-font-size", type=int, help="Notes font size in points.")
    args = parser.parse_args()
    try:
        args.handler(args)
    except (KeyError, TypeError) as error:
        if args.command != "export-pdf":
            raise
        parser.exit(1, f"export-pdf failed: Invalid timeline or corrections data ({error}).\n")
    except (ValueError, OSError, pymupdf.FileDataError, cv2.error, RuntimeError) as error:
        parser.exit(1, f"{args.command} failed: {error}\n")
