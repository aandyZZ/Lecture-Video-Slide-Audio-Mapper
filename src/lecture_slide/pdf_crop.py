"""Find a shared slide-content rectangle inside a PDF's printed margins."""

from statistics import median

import cv2
import numpy as np
import pymupdf

from .auto_crop import sampled_frames


def _raster(page, scale):
    pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csGRAY)
    return np.frombuffer(pixmap.samples, np.uint8).reshape(pixmap.height, pixmap.width)


def _patterns(frame, widths):
    ratio = frame.shape[0] / frame.shape[1]
    return [cv2.resize(frame, (width, max(1, round(width * ratio))), interpolation=cv2.INTER_AREA)
            for width in widths]


def _best_hit(reference, patterns):
    best = (-1.0, None)
    for pattern in patterns:
        height, width = pattern.shape
        if height > reference.shape[0] or width > reference.shape[1]:
            continue
        _, score, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(reference, pattern, cv2.TM_CCOEFF_NORMED))
        if score > best[0]:
            best = score, (x, y, width, height)
    return best


def suggest_pdf_crop(video, slides, video_crop, cancel_check):
    with pymupdf.open(slides) as deck:
        if deck.needs_pass or len(deck) < 3:
            return None
        sizes = {tuple(page.rect)[2:] for page in deck}
        if len(sizes) != 1:
            return None
        width, height = next(iter(sizes))
        coarse_scale = 200 / width
        references = None
        hits = {}
        for frame in sampled_frames(video):
            cancel_check()
            if video_crop:
                x, y, w, h = video_crop
                if min(x, y) < 0 or min(w, h) < 1 or y + h > frame.shape[0] or x + w > frame.shape[1]:
                    return None
                frame = frame[y:y+h, x:x+w]
            aspect = frame.shape[1] / frame.shape[0]
            if abs(aspect / (width / height) - 1) < 0.045:
                return None
            if frame.std() < 12:
                continue

            if references is None:
                references = [_raster(page, coarse_scale) for page in deck]
            maximum_width = min(200, int(height * coarse_scale * aspect))
            minimum_width = max(36, round(maximum_width * 0.72))
            widths = range(maximum_width, minimum_width - 1, -3)
            patterns = _patterns(frame, widths)
            rankings = []
            for index, reference in enumerate(references):
                cancel_check()
                score, box = _best_hit(reference, patterns)
                rankings.append((score, index, box))
            rankings.sort(reverse=True)
            score, index, box = rankings[0]
            if score < 0.82 or score - rankings[1][0] < 0.08:
                continue

            # Refit only the winning page at one pixel per PDF point.
            coarse_width = round(box[2] / coarse_scale)
            refined = _patterns(frame, range(max(1, coarse_width - 14), coarse_width + 15))
            fine_score, fine_box = _best_hit(_raster(deck[index], 1), refined)
            if fine_box is not None and fine_score > hits.get(index, (0, None))[0]:
                hits[index] = fine_score, fine_box

    boxes = [box for score, box in hits.values() if score >= 0.82]
    # Multiple distinct slides must support essentially the same printed rectangle.
    for box in boxes:
        cohort = [other for other in boxes if max(abs(a - b) for a, b in zip(box, other)) <= 4]
        if len(cohort) >= 3 and len(cohort) > len(boxes) / 2:
            return tuple(round(median(values)) for values in zip(*cohort))
    return None
