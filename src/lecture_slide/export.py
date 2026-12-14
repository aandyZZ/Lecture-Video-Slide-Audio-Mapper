"""Export original slides with selectable transcript notes."""

from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass
from html import escape
from io import BytesIO
import re

import pymupdf


_PAPER = pymupdf.paper_rect("letter")
_BODY = pymupdf.Rect(48, 75, _PAPER.width - 48, _PAPER.height - 56)
_NOTES_HEIGHT = 252
_NOTES_STYLE = "body { font-family: sans-serif; font-size: 12pt; line-height: 1.4; } p { margin: 0 0 0.7em; }"
_SENTENCE_BREAK = re.compile(r"""[.!?]["'”’\])]*\s+|\r?\n[ \t]*\r?\n""")
SLIDE_PERCENT_RANGE = (30, 100)
FONT_SIZE_RANGE = (8, 18)


@dataclass(frozen=True)
class LayoutOptions:
    slide_percent: int
    font_size: int

    def __post_init__(self):
        for value, limits, label in (
            (self.slide_percent, SLIDE_PERCENT_RANGE, "Slide size"),
            (self.font_size, FONT_SIZE_RANGE, "Notes font size"),
        ):
            low, high = limits
            if type(value) is not int or not low <= value <= high:
                raise ValueError(f"{label} must be a whole number between {low} and {high}.")

    def notes_style(self, *, combined=False):
        style = _NOTES_STYLE.replace("12pt", f"{self.font_size}pt")
        return style.replace("1.4", "1.35") if combined else style


LAYOUT_DEFAULTS = {"combined": LayoutOptions(60, 10), "separate": LayoutOptions(100, 12)}


def _paragraphs(text):
    paragraphs = re.split(r"\r?\n[ \t]*\r?\n", text)
    return "".join(f"<p>{escape(paragraph)}</p>" for paragraph in paragraphs if paragraph.strip())


def timestamp(seconds):
    minutes, seconds = divmod(round(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02}"


def _notes(document, title, html, paper=_PAPER, body=_BODY, style=_NOTES_STYLE):
    story = pymupdf.Story(html=html, user_css=style)

    def locations(_number, _filled):
        return paper, body, None

    with story.write_with_links(locations) as notes:
        for index, page in enumerate(notes):
            heading = title if index == 0 else f"{title} (continued)"
            page.insert_text((body.x0, 54), heading, fontsize=15, fontname="hebo")
        document.insert_pdf(notes)


def _fit_note_page(text, body, style):
    def place(part):
        story = pymupdf.Story(html=_paragraphs(part), user_css=style)
        more, _ = story.place(body)
        return story, bool(more)

    story, more = place(text)
    if not more:
        return story, ""

    def overflows(end):
        return place(text[:end])[1]

    ends = [match.end() for match in re.finditer(r"\s+", text) if match.end() < len(text)]
    fitting = bisect_left(ends, True, key=overflows)
    if fitting:
        limit = ends[fitting - 1]
        # Prefer complete sentences or paragraphs without leaving most of the page empty.
        boundary = max((match.end() for match in _SENTENCE_BREAK.finditer(text, 0, limit)), default=0)
        end = boundary if boundary >= 0.7 * limit else limit
    else:
        end = bisect_left(range(1, len(text)), True, key=overflows)
        if not end:
            raise ValueError("Unable to lay out a transcript passage on the notes page.")

    story, _ = place(text[:end])
    return story, text[end:]


def _combined_slide(document, slide, text, paper, body, options, cancel_check=None):
    scale = options.slide_percent / 100
    slide_width = slide.rect.width * scale
    slide_height = slide.rect.height * scale
    slide_left = (paper.width - slide_width) / 2
    slide_box = pymupdf.Rect(slide_left, 0, slide_left + slide_width, slide_height)
    if not text.strip():
        page = document.new_page(width=paper.width, height=paper.height)
        _place_slide(page, slide, slide_box)
        return

    page_body = pymupdf.Rect(body.x0, slide_height + 32, body.x1, body.y1)

    buffer = BytesIO()
    style = options.notes_style(combined=True)
    with pymupdf.DocumentWriter(buffer) as writer:
        while True:
            if cancel_check:
                cancel_check()
            story, text = _fit_note_page(text, page_body, style)
            story.draw(writer.begin_page(paper))
            writer.end_page()
            if not text:
                break
            page_body = body

    slide_number = slide.number + 1
    with pymupdf.open(stream=buffer.getvalue(), filetype="pdf") as notes:
        first = notes[0]
        _place_slide(first, slide, slide_box)
        first.insert_text((body.x0, slide_height + 24), f"Notes for slide {slide_number}", fontsize=15,
                          fontname="hebo")
        for index in range(1, len(notes)):
            notes[index].insert_text((body.x0, 46), f"Slide {slide_number} · continued", fontsize=10,
                                     color=(0.3, 0.3, 0.3))
        document.insert_pdf(notes)


def _place_slide(page, slide, box):
    if not slide.get_contents():
        return
    rotation = slide.rotation
    if rotation:
        slide.set_rotation(0)
    try:
        page.show_pdf_page(box, slide.parent, slide.number, rotate=-rotation, overlay=False)
    finally:
        if rotation:
            slide.set_rotation(rotation)


def _combined_page(originals):
    sizes = [slide.rect for slide in originals]
    width = max(_PAPER.width, max(size.width for size in sizes))
    height = max(_PAPER.height, max(size.height for size in sizes) + _NOTES_HEIGHT)
    margin = (width - min(640, width - 56)) / 2
    return pymupdf.Rect(0, 0, width, height), pymupdf.Rect(margin, 75, width - margin, height - 26)


def _separate_slide(document, slide, text, options):
    if options.slide_percent == 100:
        document.insert_pdf(slide.parent, from_page=slide.number, to_page=slide.number)
    else:
        width, height = slide.rect.width, slide.rect.height
        inset_fraction = (1 - options.slide_percent / 100) / 2
        inset_x, inset_y = width * inset_fraction, height * inset_fraction
        page = document.new_page(width=width, height=height)
        _place_slide(page, slide, pymupdf.Rect(inset_x, inset_y, width - inset_x, height - inset_y))
    if text.strip():
        _notes(document, f"Notes for slide {slide.number + 1}", _paragraphs(text), style=options.notes_style())


def preview_layout(originals, slide_index, text, layout, options):
    """Render one slide and its sample notes with the same settings as an export."""
    with pymupdf.open() as document:
        slide = originals[slide_index]
        if layout == "combined":
            paper, body = _combined_page(originals)
            _combined_slide(document, slide, text, paper, body, options)
        else:
            _separate_slide(document, slide, text, options)
        return document.tobytes()


def export_pdf(slides_path, destination, source, segments, assignments, page_count,
               cancel_check=None, *, layout="separate", options=None):
    if layout not in LAYOUT_DEFAULTS:
        raise ValueError(f"Unknown PDF layout {layout!r}.")
    options = options if options is not None else LAYOUT_DEFAULTS[layout]
    groups = defaultdict(list)
    for segment, assignment in zip(segments, assignments, strict=True):
        page = assignment["pdf_page_index"]
        groups[page].append(segment)

    with pymupdf.open(slides_path) as originals, pymupdf.open() as document:
        if originals.needs_pass or len(originals) != page_count:
            raise ValueError("The slide PDF must be unlocked and match the timeline's page count.")
        paper, body = _PAPER, _BODY
        if layout == "combined":
            paper, body = _combined_page(originals)
        for index in range(len(originals)):
            if cancel_check:
                cancel_check()
            text = _group_text(source, groups[index])
            if layout == "combined":
                _combined_slide(document, originals[index], text, paper, body, options, cancel_check)
            else:
                _separate_slide(document, originals[index], text, options)
        if groups[None]:
            style = options.notes_style(combined=layout == "combined")
            _notes(document, "Unmatched transcript", _appendix_html(source, groups[None]), paper, body, style)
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
