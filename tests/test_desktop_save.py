import errno
from threading import Event

import pytest

from lecture_slide import desktop


def test_default_save_folder_prefers_downloads_then_desktop(tmp_path, monkeypatch):
    monkeypatch.setattr(desktop.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(desktop.sys, "platform", "darwin")
    downloads, fallback = tmp_path / "Downloads", tmp_path / "Desktop"
    fallback.mkdir()
    assert desktop.default_save_directory() == fallback
    downloads.mkdir()
    assert desktop.default_save_directory() == downloads


def test_windows_default_uses_redirected_user_folders(tmp_path, monkeypatch):
    monkeypatch.setattr(desktop.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(desktop.sys, "platform", "win32")
    redirected_downloads = tmp_path / "My downloaded files"
    redirected_desktop = tmp_path / "My desktop files"
    redirected_desktop.mkdir()
    monkeypatch.setattr(desktop, "_windows_folder",
                        lambda folder_id: redirected_downloads if folder_id.startswith("374DE") else redirected_desktop)
    assert desktop.default_save_directory() == redirected_desktop
    redirected_downloads.mkdir()
    assert desktop.default_save_directory() == redirected_downloads


def test_read_only_destination_stops_before_processing(tmp_path, monkeypatch):
    def read_only(**_kwargs):
        raise OSError(errno.EROFS, "Read-only file system")

    monkeypatch.setattr(desktop, "TemporaryFile", read_only)
    with pytest.raises(ValueError, match="Choose a writable folder"):
        desktop.create_study_pdf(None, None, None, None, tmp_path / "study.pdf", None, None,
                                 lambda _: pytest.fail("Processing started for a read-only destination"))


def test_cancel_during_processing_cleans_workspace_and_skips_export(tmp_path, monkeypatch):
    cancel = Event()
    workspaces = []

    def detect(args, check_cancelled):
        workspaces.append(args.output_dir.parent)
        args.output_dir.mkdir()
        cancel.set()
        check_cancelled()

    monkeypatch.setattr(desktop, "detect", detect)
    monkeypatch.setattr(desktop, "align_transcript", lambda *_: pytest.fail("Speech processing started"))
    destination = tmp_path / "study.pdf"
    with pytest.raises(desktop.ProcessingCancelled):
        desktop.create_study_pdf(None, None, None, None, destination, None, None, lambda _: None, cancel,
                                 auto_pdf_crop=False)
    assert workspaces and not workspaces[0].exists()
    assert not destination.exists()


def test_cancel_at_save_leaves_no_output_or_staging_files(tmp_path):
    source = tmp_path / "source.pdf"
    source.write_bytes(b"complete PDF")
    destination = tmp_path / "study.pdf"

    def cancel_after_copy():
        assert not destination.exists()
        assert list(tmp_path.glob(".lecture-slide-*/study.pdf"))
        if cancel_after_copy.called:
            raise desktop.ProcessingCancelled
        cancel_after_copy.called = True

    cancel_after_copy.called = False
    with pytest.raises(desktop.ProcessingCancelled):
        desktop._publish_pdf(source, destination, cancel_after_copy)
    assert list(tmp_path.iterdir()) == [source]


def test_publish_commits_complete_pdf_without_overwriting(tmp_path):
    source = tmp_path / "source.pdf"
    source.write_bytes(b"complete PDF")
    destination = tmp_path / "study.pdf"
    desktop._publish_pdf(source, destination, lambda: None)
    assert destination.read_bytes() == b"complete PDF"
    source.write_bytes(b"replacement PDF")
    with pytest.raises(FileExistsError):
        desktop._publish_pdf(source, destination, lambda: None)
    assert destination.read_bytes() == b"complete PDF"
    assert not list(tmp_path.glob(".lecture-slide-*"))
