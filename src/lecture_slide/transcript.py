"""Recover timing for exact spans of a supplied UTF-8 transcript."""

from dataclasses import dataclass
from difflib import SequenceMatcher
import re
import unicodedata


_WORD = re.compile(r"[^\W_]+(?:['’][^\W_]+)*", re.UNICODE)
_SENTENCE_END = re.compile(r"""[.!?]["'”’\])]*\s""")
_PARAGRAPH_END = re.compile(r"\r?\n[ \t]*\r?\n")


@dataclass(frozen=True)
class TimedWord:
    token: str
    start: float
    end: float


def _normalize(token):
    return unicodedata.normalize("NFKC", token).casefold().replace("’", "'")


def speech_tokens(text, start, end):
    return [TimedWord(_normalize(match.group()), start, end) for match in _WORD.finditer(text)]


def _passages(source, words):
    """Partition the source while preferring paragraph and sentence boundaries."""
    first = 0
    for last in range(1, len(words)):
        gap = source[words[last - 1].end():words[last].start()]
        count = last - first
        if count >= 36 or _PARAGRAPH_END.search(gap) or (count >= 8 and _SENTENCE_END.search(gap)):
            yield first, last
            first = last
    yield first, len(words)


def align(source, recognized):
    """Use ordered ASR anchors for timing and retain all original characters."""
    words = list(_WORD.finditer(source))
    normalized = [_normalize(match.group()) for match in words]
    comparison = SequenceMatcher(None, normalized, [word.token for word in recognized], autojunk=False)
    anchors = {}
    for source_index, recognized_index, size in comparison.get_matching_blocks():
        for offset in range(size):
            anchors[source_index + offset] = recognized_index + offset

    segments = []
    start_char = 0
    for first, stop in _passages(source, words):
        end_char = words[stop].start() if stop < len(words) else len(source)
        matches = [(index, anchors[index]) for index in range(first, stop) if index in anchors]
        coverage = len(matches) / (stop - first) if stop > first else 0.0
        start, end = _supported_range(matches, recognized, first, stop, coverage)
        segments.append({
            "segment_id": f"seg-{len(segments) + 1:04}",
            "source_start_char": start_char,
            "source_end_char": end_char,
            "start_seconds": start,
            "end_seconds": end,
            "alignment_status": "aligned" if start is not None else "unaligned",
            "matched_word_count": len(matches),
            "source_word_count": stop - first,
        })
        start_char = end_char
    return segments


def _supported_range(matches, recognized, first, stop, coverage):
    if len(matches) < min(4, stop - first) or coverage < 0.67:
        return None, None
    first_source, first_recognized = matches[0]
    last_source, last_recognized = matches[-1]
    if first_source - first > 3 or stop - 1 - last_source > 3:
        return None, None
    # Widely separated anchors can reflect skipped text, a pause, or repeated words.
    if any(b[1] - a[1] > max(8, 3 * (b[0] - a[0])) for a, b in zip(matches, matches[1:])):
        return None, None
    start = recognized[first_recognized].start
    end = recognized[last_recognized].end
    return (start, end) if 0 <= start < end else (None, None)
