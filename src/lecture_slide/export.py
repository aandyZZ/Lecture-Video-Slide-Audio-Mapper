"""Export original slides followed by selectable transcript notes."""

from collections import defaultdict
from html import escape
import re

import pymupdf


_PAPER = pymupdf.paper_rect("letter")
_BODY = pymupdf.Rect(48, 75, _PAPER.width - 48, _PAPER.height - 56)


def _paragraphs(text):
    paragraphs = re.split(r"\r?\n[ \t]*\r?\n", text)
    return "".join(f"<p>{escape(paragraph)}</p>" for paragraph in paragraphs if paragraph.strip())


def timestamp(seconds):
    minutes, seconds = divmod(round(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02}"


def _notes(document, title, html):
    style = "body { font-family: sans-serif; font-size: 12pt; line-height: 1.4; } p { margin: 0 0 0.7em; }"
    story = pymupdf.Story(html=html, user_css=style)

    def locations(_number, _filled):
        return _PAPER, _BODY, None

    with story.write_with_links(locations) as notes:
        for index, page in enumerate(notes):
            heading = title if index == 0 else f"{title} (continued)"
            page.insert_text((48, 54), heading, fontsize=15, fontname="hebo")
        document.insert_pdf(notes)


def export_pdf(slides_path, destination, source, segments, assignments, page_count, cancel_check=None):
    groups = defaultdict(list)
    for segment, assignment in zip(segments, assignments, strict=True):
        page = assignment["pdf_page_index"]
        groups[page].append(segment)

    with pymupdf.open(slides_path) as originals, pymupdf.open() as document:
        if originals.needs_pass or len(originals) != page_count:
            raise ValueError("The slide PDF must be unlocked and match the timeline's page count.")
        for index in range(len(originals)):
            if cancel_check:
                cancel_check()
            document.insert_pdf(originals, from_page=index, to_page=index)
            if groups[index]:
                _notes(document, f"Notes for slide {index + 1}", _paragraphs(_group_text(source, groups[index])))
        if groups[None]:
            _notes(document, "Unmatched transcript", _appendix_html(source, groups[None]))
        document.save(destination, garbage=3, deflate=True)


def _group_text(source, segments):
    pieces = []
    previous_end = None
    for segment in segments:
        start, end = segment["source_start_char"], segment["source_end_char"]
        if previous_end is not None and start != previous_end:
            pieces.append("\n\n")
        pieces.append(source[start:end])
        previous_end = end
    return "".join(pieces)


def _appendix_html(source, segments):
    entries = []
    for segment in segments:
        start, end = segment["start_seconds"], segment["end_seconds"]
        label = "Video time unavailable" if start is None or end is None else (
            f"Video {timestamp(start)}–{timestamp(end)}")
        passage = source[segment["source_start_char"]:segment["source_end_char"]]
        entries.append(f"<p><strong>{label}</strong><br>{escape(passage)}</p>")
    return "".join(entries)
