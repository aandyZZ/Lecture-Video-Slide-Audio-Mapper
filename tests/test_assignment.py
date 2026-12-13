from lecture_slide.assignment import assign


def test_revisits_boundaries_and_manual_corrections_preserve_all_segments():
    slides = {
        "source_files": {"video": "lecture.mp4"},
        "start_seconds": 0, "end_seconds": 25, "page_count": 3,
        "slide_intervals": [
            {"start_seconds": 0, "end_seconds": 5, "pdf_page_index": 0},
            {"start_seconds": 5, "end_seconds": 10, "pdf_page_index": 2},
            {"start_seconds": 10, "end_seconds": 15, "pdf_page_index": None},
            {"start_seconds": 15, "end_seconds": 25, "pdf_page_index": 0},
        ],
    }
    segments = [
        {"segment_id": str(i), "start_seconds": start, "end_seconds": end,
         "source_start_char": i * 10, "source_end_char": (i + 1) * 10,
         "matched_word_count": 6, "source_word_count": 6}
        for i, (start, end) in enumerate([(1, 4), (4, 7), (8, 12), (13, 17), (20, 23), (None, None)])
    ]
    transcript = {"source_files": {"video": "lecture.mp4"}, "source_character_count": 60,
                  "transcript_segments": segments}
    automatic = assign(slides, transcript)
    assert [row["pdf_page_index"] for row in automatic] == [0, 2, None, None, 0, None]
    assert automatic[1]["review_flags"] == ["crosses_slide_boundary"]
    assert automatic[2]["review_flags"] == ["no_slide_has_majority_overlap"]
    edited = assign(slides, transcript, {"2": 3, "4": None})
    assert [row["segment_id"] for row in edited] == [str(i) for i in range(6)]
    assert edited[2]["pdf_page_index"] == 2 and edited[2]["method"] == "manual"
    assert edited[4]["pdf_page_index"] is None and edited[4]["method"] == "manual"
