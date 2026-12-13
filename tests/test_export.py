import pymupdf

from lecture_slide.export import export_pdf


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
