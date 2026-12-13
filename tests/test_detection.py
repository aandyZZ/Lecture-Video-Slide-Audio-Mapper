import json
import sys

import av
import numpy as np
import pymupdf
import pytest

from lecture_slide.cli import main
from lecture_slide.matching import Matcher, Sample, assemble, recover_reveals, select_sample
from lecture_slide.media import prepare_frame


def test_timeline_preserves_revisits_and_unmatched_runs():
    pages = [0, 0, 2, 2, None, None, 0, 0]
    intervals = assemble([Sample(i * 2, page, 0.9) for i, page in enumerate(pages)], 0, 16)
    assert [item["pdf_page_index"] for item in intervals] == [0, 2, None, 0]
    assert [item["start_seconds"] for item in intervals] == [0, 3, 7, 11]
    assert intervals[-1]["end_seconds"] == 16
    assert intervals[1]["start_bracket_seconds"] == (2, 4)


def test_ambiguous_and_brief_matches_remain_unknown():
    assert select_sample(0, [0.97, 0.96], 0.7, 0.02).page is None
    assert assemble([Sample(0, 1, 0.99)], 0, 1)[0]["status"] == "unmatched"


def test_crop_and_mask_exclude_overlay():
    clean = np.full((100, 140), 255, dtype=np.uint8)
    clean[40:90, 25:120] = 30
    overlay = clean.copy()
    overlay[10:35, 90:130] = 0
    crop = (10, 5, 120, 90)
    reference, visible = prepare_frame(clean, crop, [(88, 8, 42, 30)])
    observed, _ = prepare_frame(overlay, crop, [(88, 8, 42, 30)])
    assert Matcher([reference], visible).scores(observed)[0] == pytest.approx(1.0)
    assert Matcher([reference], np.ones_like(visible)).scores(observed)[0] < 0.95


def test_partial_reveal_requires_distinctive_content_and_later_full_match():
    partial = np.ones((90, 160), dtype=np.float32)
    partial[20:46, 100:130] = 0.1
    full = partial.copy()
    full[58:77, 25:70] = 0.2
    other = full.copy()
    other[20:46, 100:130] = 1
    visible = np.ones_like(full, dtype=bool)
    scores = Matcher([full, other], visible).partial_scores(partial)
    assert select_sample(2, scores, 0.75, 0.08).page == 0
    shared = partial.copy()
    shared[58:77, 25:70] = 0.7
    scores = Matcher([full, shared], visible).partial_scores(partial)
    assert select_sample(2, scores, 0.75, 0.08).page is None

    samples = [Sample(0, None, 0.2), Sample(2, None, 0.5), Sample(4, None, 0.5),
               Sample(6, 0, 0.9), Sample(8, 0, 0.9)]
    candidates = {1: Sample(2, 0, 0.9), 2: Sample(4, 0, 0.9)}
    intervals = assemble(recover_reveals(samples, candidates), 0, 10)
    assert [row["pdf_page_index"] for row in intervals] == [None, 0]
    assert intervals[1]["start_seconds"] == 1
    assert intervals[1]["partial_reveal_sample_count"] == 2
    assert recover_reveals(samples[:4], candidates) == samples[:4]
    assert recover_reveals(samples, {2: candidates[2]}) == samples


def test_cli_with_generated_lecture(tmp_path, monkeypatch):
    slides = tmp_path / "slides café.pdf"
    video = tmp_path / "lecture excerpt.mp4"
    output = tmp_path / "study output"
    images = []
    with pymupdf.open() as document:
        for box in ((0, 0, 72, 119), (88, 0, 159, 119), (0, 55, 159, 119)):
            page = document.new_page(width=160, height=120)
            page.draw_rect(box, fill=(0, 0, 0))
            pixmap = page.get_pixmap(colorspace=pymupdf.csGRAY)
            gray = np.frombuffer(pixmap.samples, np.uint8).reshape(120, 160)
            images.append(np.repeat(gray[:, :, None], 3, axis=2))
        document.save(slides)

    clip = np.full_like(images[0], 127)
    with av.open(str(video), "w") as container:
        stream = container.add_stream("mpeg4", rate=4)
        stream.width, stream.height, stream.pix_fmt = 160, 120, "yuv420p"
        for image in [images[0]] * 8 + [images[2]] * 8 + [clip] * 8 + [images[0]] * 8:
            for packet in stream.encode(av.VideoFrame.from_ndarray(image, format="rgb24")):
                container.mux(packet)
        for packet in stream.encode():
            container.mux(packet)

    monkeypatch.setattr(sys, "argv", [
        "lecture-slide", "detect-slides", "--video", str(video), "--slides", str(slides),
        "--output-dir", str(output), "--start", "0.5", "--sample-every", "0.5",
    ])
    main()
    result = json.loads((output / "slide_timeline.json").read_text(encoding="utf-8"))
    assert result["start_seconds"] == 0.5
    assert result["end_seconds"] == 8
    assert [item["pdf_page_index"] for item in result["slide_intervals"]] == [0, 2, None, 0]
    assert "Deck pages without a match in this window: 2." in (output / "slide_report.md").read_text(encoding="utf-8")
    assert not (output / "debug").exists()
