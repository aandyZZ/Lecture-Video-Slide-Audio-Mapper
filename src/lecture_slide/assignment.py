"""Assign intact transcript passages to the slide visible for most of their speech."""

from collections import defaultdict
import math


def assign(slides, transcript, corrections=None):
    if slides["source_files"]["video"] != transcript["source_files"]["video"]:
        raise ValueError("The timelines name different lecture recordings.")
    corrections = {} if corrections is None else corrections
    intervals = slides["slide_intervals"]
    segments = transcript["transcript_segments"]
    _validate(slides, segments, transcript["source_character_count"])
    ids = [segment["segment_id"] for segment in segments]
    if len(ids) != len(set(ids)):
        raise ValueError("Transcript segment IDs must be unique.")
    if set(corrections) - set(ids):
        raise ValueError("A correction refers to an unknown transcript segment.")
    assignments = []
    for segment in segments:
        segment_id = segment["segment_id"]
        page, flags = _best_slide(segment, intervals)
        method = "maximum_overlap"
        if segment_id in corrections:
            requested = corrections[segment_id]
            if requested is not None and (type(requested) is not int or
                                          not 1 <= requested <= slides["page_count"]):
                raise ValueError(f"The correction for {segment_id} needs a valid slide number or null.")
            page = requested - 1 if requested is not None else None
            flags = []
            method = "manual"
        assignments.append({
            "segment_id": segment_id,
            "pdf_page_index": page,
            "status": "unmatched" if page is None else "assigned",
            "method": method,
            "review_flags": flags,
        })
    return assignments


def _validate(slides, segments, char_count):
    previous = 0
    for segment in segments:
        start, end = segment["source_start_char"], segment["source_end_char"]
        if start != previous or not start < end <= char_count:
            raise ValueError("Transcript spans must cover the source once in source order.")
        previous = end
    if previous != char_count:
        raise ValueError("Transcript spans do not cover the whole source.")

    previous = slides["start_seconds"]
    for interval in slides["slide_intervals"]:
        start, end = interval["start_seconds"], interval["end_seconds"]
        page = interval["pdf_page_index"]
        if start != previous or not math.isfinite(end) or end <= start:
            raise ValueError("Slide intervals must be contiguous and in time order.")
        if page is not None and (type(page) is not int or not 0 <= page < slides["page_count"]):
            raise ValueError("The timeline contains an invalid slide index.")
        previous = end
    if previous != slides["end_seconds"]:
        raise ValueError("Slide intervals do not cover the declared recording window.")


def _best_slide(segment, intervals):
    start, end = segment["start_seconds"], segment["end_seconds"]
    if start is None or end is None:
        return None, ["no_passage_time"]
    if not (math.isfinite(start) and math.isfinite(end) and 0 <= start < end):
        raise ValueError("The transcript timeline contains an invalid passage time.")
    overlap = defaultdict(float)
    for interval in intervals:
        covered = min(end, interval["end_seconds"]) - max(start, interval["start_seconds"])
        if covered > 0 and interval["pdf_page_index"] is not None:
            overlap[interval["pdf_page_index"]] += covered
    if not overlap:
        return None, ["no_matched_slide_in_range"]
    duration = end - start
    page = max(overlap, key=overlap.get)
    if overlap[page] <= duration / 2:
        return None, ["no_slide_has_majority_overlap"]
    flags = []
    if overlap[page] < duration - 1e-6:
        flags.append("crosses_slide_boundary")
    if segment["matched_word_count"] < 0.85 * segment["source_word_count"]:
        flags.append("sparse_speech_anchors")
    return page, flags
