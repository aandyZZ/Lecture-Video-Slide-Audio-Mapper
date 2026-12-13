"""Suggest stable slide boundaries without treating a dark slide as a border."""

from collections import Counter

import av
import numpy as np


def _active_bounds(profile):
    active = np.flatnonzero(profile > 0.03)
    if not active.size:
        return 0, len(profile)
    start, stop = int(active[0]), int(active[-1]) + 1
    # Preserve thin edge margins, which are easily confused with compression noise.
    return (0 if start < 0.01 * len(profile) else start,
            len(profile) if len(profile) - stop < 0.01 * len(profile) else stop)


def _frame_box(gray):
    active = gray > 24
    if active.mean() < 0.20:
        return None
    height, width = gray.shape
    top, bottom = _active_bounds(active.mean(axis=1))
    left, right = _active_bounds(active[top:bottom].mean(axis=0))
    if bottom - top < 0.6 * height or right - left < 0.6 * width:
        return None

    region = active[top:bottom, left:right]
    band = max(1, region.shape[0] // 10)
    outer = (region[:band].mean(axis=0) + region[-band:].mean(axis=0)) / 2
    reaches_both_edges = np.flatnonzero(outer > 0.80)
    if reaches_both_edges.size:
        a, b = int(reaches_both_edges[0]), int(reaches_both_edges[-1]) + 1
        span = region.shape[1]
        # A shorter region beside the slides can be a presenter feed. Require
        # empty outer bands, visible content inside the side region, and a typical slide ratio.
        if a >= 0.10 * span and b == span and _is_side_panel(region[:, :a], outer[:a], b - a):
            left += a
        elif a == 0 and span - b >= 0.10 * span and _is_side_panel(region[:, b:], outer[b:], b - a):
            right = left + b
    return left, top, right - left, bottom - top


def _is_side_panel(panel, outer, slide_width):
    ratio = slide_width / panel.shape[0]
    typical_slide = any(abs(ratio / target - 1) < 0.035 for target in (4 / 3, 16 / 9))
    return typical_slide and outer.mean() < 0.06 and panel.mean() > 0.12


def consistent_box(frames):
    frames = iter(frames)
    counts = Counter()
    full = None
    total = 0
    for frame in frames:
        height, width = frame.shape
        if full is not None and full != (0, 0, width, height):
            return None
        full = (0, 0, width, height)
        counts[_frame_box(frame)] += 1
        total += 1

    # Require agreement on exact pixel coordinates across several time samples.
    for box, count in counts.most_common(1):
        if box != full and count >= 3 and count > total / 2:
            return box
    return None


def sampled_frames(path):
    with av.open(str(path)) as video:
        if not video.streams.video:
            return
        stream = video.streams.video[0]
        duration = (float(stream.duration * stream.time_base) if stream.duration is not None
                    else (video.duration or 0) / av.time_base)
        if duration <= 0:
            return
        origin = float((stream.start_time or 0) * stream.time_base)

        for fraction in (0.07, 0.23, 0.47, 0.71, 0.90):
            moment = origin + duration * fraction
            video.seek(int(moment / stream.time_base), stream=stream)
            for frame in video.decode(stream):
                if frame.time is not None and frame.time >= moment:
                    yield frame.to_ndarray(format="gray")
                    break


def suggest_video_crop(path):
    return consistent_box(sampled_frames(path))
