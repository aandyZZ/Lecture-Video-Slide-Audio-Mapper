import numpy as np
import pymupdf

from lecture_slide import pdf_crop


def test_suggests_shared_printed_margins_only_with_distinct_matching_slides(tmp_path, monkeypatch):
    slides = tmp_path / "printed.pdf"
    content = pymupdf.Rect(4, 20, 196, 128)
    frames = []
    random = np.random.default_rng(52)
    with pymupdf.open() as deck:
        for _ in range(3):
            page = deck.new_page(width=200, height=150)
            for x, y in random.integers((12, 27), (178, 112), size=(24, 2)):
                page.draw_rect(pymupdf.Rect(x, y, x + 10, y + 8), fill=(.15, .15, .15))
            pixmap = page.get_pixmap(clip=content, colorspace=pymupdf.csGRAY)
            frames.append(np.frombuffer(pixmap.samples, np.uint8).reshape(pixmap.height, pixmap.width))
        deck.save(slides)

    monkeypatch.setattr(pdf_crop, "sampled_frames", lambda _video: iter(frames))
    result = pdf_crop.suggest_pdf_crop("sample.mp4", slides, None, lambda: None)
    assert all(abs(a - b) <= 1 for a, b in zip(result, (4, 20, 192, 108)))
    monkeypatch.setattr(pdf_crop, "sampled_frames", lambda _video: iter([frames[0]] * 5))
    assert pdf_crop.suggest_pdf_crop("sample.mp4", slides, None, lambda: None) is None
