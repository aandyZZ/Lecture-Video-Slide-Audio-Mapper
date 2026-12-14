import pymupdf
import pytest

from lecture_slide.export import LayoutOptions, export_pdf, preview_layout


def test_export_preserves_slides_and_continues_selectable_notes(tmp_path):
    slides = tmp_path / "slides.pdf"
    output = tmp_path / "study.pdf"
    with pymupdf.open() as deck:
        deck.new_page(width=480, height=270).insert_text((30, 40), "Original slide 1")
        deck.new_page(width=540, height=300).insert_text((30, 40), "Original slide 2")
        deck.save(slides)
    notes = "café & angle < 20. " * 600 + "End of notes."
    appendix = " One unmatched passage."
    untimed = " Passage without a time."
    export_pdf(slides, output, notes + appendix + untimed, [
        {"source_start_char": 0, "source_end_char": len(notes)},
        {"source_start_char": len(notes), "source_end_char": len(notes + appendix),
         "start_seconds": 210, "end_seconds": 216},
        {"source_start_char": len(notes + appendix), "source_end_char": len(notes + appendix + untimed),
         "start_seconds": None, "end_seconds": None},
    ], [{"pdf_page_index": 0}, {"pdf_page_index": None}, {"pdf_page_index": None}], 2)

    with pymupdf.open(output) as result:
        assert result[0].rect == pymupdf.Rect(0, 0, 480, 270)
        assert result[-2].rect == pymupdf.Rect(0, 0, 540, 300)
        assert "Original slide 1" in result[0].get_text()
        assert "Original slide 2" in result[-2].get_text()
        assert "Notes for slide 1 (continued)" in result[2].get_text()
        text = " ".join(" ".join(result[i].get_text(clip=pymupdf.Rect(0, 75, 612, 792))
                                 for i in range(1, len(result) - 2)).split())
        assert text == " ".join(notes.split())
        assert "Unmatched transcript" in result[-1].get_text()
        text = result[-1].get_text()
        assert f"Video 00:03:30–00:03:36\n{appendix.strip()}" in text
        assert f"Video time unavailable\n{untimed.strip()}" in text


def test_combined_layout_uses_uniform_pages_and_splits_long_notes(tmp_path):
    slides = tmp_path / "slides.pdf"
    destination = tmp_path / "combined.pdf"
    with pymupdf.open() as deck:
        slide = deck.new_page(width=480, height=270)
        slide.insert_text((30, 40), "Original rotated slide")
        slide.set_cropbox(pymupdf.Rect(10, 14, 440, 240))
        slide.set_rotation(90)
        deck.new_page(width=540, height=300).insert_text((30, 40), "Slide without notes")
        deck.save(slides)

    notes = " ".join(f"Sentence {i} has selectable café notes." for i in range(300))
    unmatched = " One passage without a slide."
    export_pdf(slides, destination, notes + unmatched, [
        {"source_start_char": 0, "source_end_char": len(notes)},
        {"source_start_char": len(notes), "source_end_char": len(notes + unmatched),
         "start_seconds": None, "end_seconds": None},
    ], [{"pdf_page_index": 0}, {"pdf_page_index": None}], 2, layout="combined")

    with pymupdf.open(slides) as deck, pymupdf.open(destination) as result:
        first = result[0]
        assert all(page.rect == first.rect for page in result)
        height = deck[0].rect.height * 0.60
        assert first.search_for("Original rotated slide")[0].y1 < height
        assert "Notes for slide 1" in first.get_text()
        assert result[1].get_text(clip=pymupdf.Rect(0, 0, first.rect.width, 60)).strip() == "Slide 1 · continued"
        assert result[-2].get_text().strip() == "Slide without notes"
        assert unmatched.strip() in result[-1].get_text()
        note_rects = [pymupdf.Rect(0, height + 32, first.rect.width, first.rect.height)]
        note_rects.extend(pymupdf.Rect(0, 75, page.rect.width, page.rect.height) for page in result[1:-2])
        text = []
        for page, clip in zip(result[:-2], note_rects, strict=True):
            spans = [span for block in page.get_text("dict", clip=clip)["blocks"]
                     for line in block["lines"] for span in line["spans"]]
            assert all(span["size"] == 10 for span in spans)
            body = page.get_text(clip=clip).strip()
            assert body.startswith("Sentence ") and body.endswith("notes.")
            text.append(body)
        assert " ".join(" ".join(text).split()) == " ".join(notes.split())


@pytest.mark.parametrize("layout", ["combined", "separate"])
def test_custom_layout_preview_matches_export_for_the_same_slide_and_text(tmp_path, layout):
    slides = tmp_path / "slides.pdf"
    destination = tmp_path / "combined.pdf"
    with pymupdf.open() as deck:
        deck.new_page(width=792, height=612).insert_text((30, 40), "Slide content")
        deck.save(slides)
    text = " ".join(f"Sentence {index} contains example notes." for index in range(110))
    options = LayoutOptions(slide_percent=75, font_size=14)
    export_pdf(slides, destination, text, [{"source_start_char": 0, "source_end_char": len(text)}],
               [{"pdf_page_index": 0}], 1, layout=layout, options=options)

    with pymupdf.open(slides) as deck, pymupdf.open(destination) as result:
        rendered = preview_layout(deck, 0, text, layout, options)
        with pymupdf.open(stream=rendered, filetype="pdf") as preview:
            assert len(preview) == len(result) > 1
            for proposed, exported in zip(preview, result, strict=True):
                assert proposed.rect == exported.rect
                assert proposed.get_pixmap().samples == exported.get_pixmap().samples
        notes = result[0] if layout == "combined" else result[1]
        top = 612 * 0.75 + 32 if layout == "combined" else 75
        body = pymupdf.Rect(0, top, notes.rect.width, notes.rect.height)
        spans = [span for block in notes.get_text("dict", clip=body)["blocks"]
                 for line in block.get("lines", ()) for span in line["spans"]]
        assert {span["size"] for span in spans} == {14}
        slide_spans = result[0].get_text("dict", clip=pymupdf.Rect(0, 0, 792, top if layout == "combined" else 612))
        assert any(span["text"] == "Slide content" and span["size"] == pytest.approx(8.25)
                   for block in slide_spans["blocks"] for line in block.get("lines", ())
                   for span in line["spans"])
