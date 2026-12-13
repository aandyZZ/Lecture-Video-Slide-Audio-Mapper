import numpy as np

from lecture_slide.auto_crop import consistent_box


def test_suggest_letterbox_bounds_across_frames_with_dark_slides():
    frame = np.zeros((120, 160), np.uint8)
    frame[15:105, :] = 240
    dark = np.zeros_like(frame)
    dark[40:60, 70:90] = 240
    assert consistent_box([frame, dark, frame, frame, dark]) == (0, 15, 160, 90)
    assert consistent_box([dark] * 5) is None


def test_suggest_pillarbox_bounds():
    frame = np.zeros((90, 200), np.uint8)
    frame[:, 20:180] = 240
    assert consistent_box([frame] * 5) == (20, 0, 160, 90)


def test_excludes_shorter_presenter_panel_on_either_side():
    frame = np.zeros((120, 210), np.uint8)
    frame[15:105, :160] = 240
    frame[43:77, 160:] = 85
    assert consistent_box([frame] * 5) == (0, 15, 160, 90)
    assert consistent_box([frame[:, ::-1]] * 5) == (50, 15, 160, 90)


def test_keeps_full_frame_when_layout_changes_or_borders_are_absent():
    full = np.full((120, 160), 220, np.uint8)
    top = full.copy()
    top[:15] = 0
    bottom = full.copy()
    bottom[105:] = 0
    assert consistent_box([full] * 5) is None
    assert consistent_box([full, top, top, bottom, bottom]) is None
