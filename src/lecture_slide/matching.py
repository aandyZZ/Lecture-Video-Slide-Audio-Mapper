"""Visual matching and conversion of sampled evidence into intervals."""

from dataclasses import dataclass
from itertools import groupby
from statistics import mean

import cv2
import numpy as np


@dataclass(frozen=True)
class Sample:
    seconds: float
    page: int | None
    score: float
    partial_reveal: bool = False


def _average(image):
    return cv2.blur(image, (7, 7))


class Matcher:
    def __init__(self, pages, visible):
        self.pages = [(page, _average(page), _average(page * page)) for page in pages]
        self.visible = cv2.erode(visible.astype(np.uint8), np.ones((7, 7), np.uint8)).astype(bool)
        if self.visible.mean() < 0.1:
            raise ValueError("Too little of the slide is visible. Reduce the masks.")

    def scores(self, frame):
        return [float(image[self.visible].mean()) for image in self._similarities(frame)]

    def partial_scores(self, frame):
        # Compare contrast that already exists in the frame. Empty areas may be
        # waiting for an animation, so they carry no evidence either way.
        variance = _average(frame * frame) - _average(frame)**2
        content = self.visible & (variance > 0.003)
        if content.sum() < 0.035 * self.visible.sum():
            return []
        return [float(image[content].mean()) for image in self._similarities(frame)]

    def _similarities(self, frame):
        frame_mean = _average(frame)
        frame_variance = _average(frame * frame) - frame_mean**2
        for page, page_mean, page_square_mean in self.pages:
            covariance = _average(frame * page) - frame_mean * page_mean
            variance = frame_variance + page_square_mean - page_mean**2
            similarity = ((2 * frame_mean * page_mean + 0.01**2) * (2 * covariance + 0.03**2)
                          / ((frame_mean**2 + page_mean**2 + 0.01**2) * (variance + 0.03**2)))
            yield similarity


def select_sample(seconds, scores, minimum, margin):
    ranked = sorted(range(len(scores)), key=scores.__getitem__, reverse=True)
    best = ranked[0]
    separated = len(ranked) == 1 or scores[best] - scores[ranked[1]] >= margin
    page = best if scores[best] >= minimum and separated else None
    return Sample(seconds, page, scores[best])


def recover_reveals(samples, partial_candidates):
    """Extend a confirmed page backwards over distinctive partial matches."""
    recovered = samples.copy()
    first = 0
    for page, group in groupby(samples, key=lambda sample: sample.page):
        last = first + sum(1 for _ in group)
        if page is not None and last - first >= 2:
            index = first - 1
            while index >= 0 and samples[index].page is None:
                candidate = partial_candidates.get(index)
                if (candidate is None or candidate.page != page or
                        samples[first].seconds - candidate.seconds > 30):
                    break
                index -= 1
            if first - index > 2:
                for offset in range(index + 1, first):
                    candidate = partial_candidates[offset]
                    recovered[offset] = Sample(candidate.seconds, page, candidate.score, partial_reveal=True)
        first = last
    return recovered


def assemble(samples, start, end):
    """Require two adjacent samples to confirm a page and retain unknown gaps."""
    if not samples:
        return [_interval(None, start, end, [], None, None)]

    confirmed = []
    for page, group in groupby(samples, key=lambda sample: sample.page):
        run = list(group)
        confirmed.extend([page if len(run) >= 2 else None] * len(run))

    intervals = []
    cursor = 0
    for page, group in groupby(confirmed):
        stop = cursor + sum(1 for _ in group)
        left = (samples[cursor - 1].seconds, samples[cursor].seconds) if cursor else None
        right = (samples[stop - 1].seconds, samples[stop].seconds) if stop < len(samples) else None
        intervals.append(_interval(page, mean(left) if left else start,
                                   mean(right) if right else end, samples[cursor:stop], left, right))
        cursor = stop
    return intervals


def _interval(page, start, end, samples, left, right):
    full_samples = [sample for sample in samples if not sample.partial_reveal]
    return {
        "pdf_page_index": page,
        "start_seconds": start,
        "end_seconds": end,
        "status": "matched" if page is not None else "unmatched",
        "match_score": mean(s.score for s in full_samples) if full_samples else None,
        "partial_reveal_sample_count": len(samples) - len(full_samples),
        "audit_seconds": full_samples[len(full_samples) // 2].seconds if page is not None else None,
        "start_bracket_seconds": left,
        "end_bracket_seconds": right,
    }
