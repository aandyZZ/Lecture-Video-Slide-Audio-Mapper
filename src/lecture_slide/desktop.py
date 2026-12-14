"""Local file-picker interface for the study PDF workflow."""

from argparse import Namespace
import ctypes
import json
import os
from pathlib import Path
from queue import Empty, SimpleQueue
import subprocess
import sys
from tempfile import TemporaryDirectory, TemporaryFile
from threading import Event, Thread
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from uuid import UUID

from .cli import align_transcript, build_pdf, detect
from .auto_crop import suggest_video_crop
from .crop_picker import CropPicker
from .export import LAYOUT_DEFAULTS
from .layout_preview import LayoutPreview
from .pdf_crop import suggest_pdf_crop


_LAYOUT_OPTIONS = {
    "Slide and notes on the same page": "combined",
    "Separate slide and notes pages": "separate",
}


def _windows_folder(folder_id):
    guid = (ctypes.c_ubyte * 16).from_buffer_copy(UUID(folder_id).bytes_le)
    value = ctypes.c_wchar_p()
    result = ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(value))
    try:
        return Path(value.value) if result == 0 and value.value else None
    finally:
        if value:
            ctypes.windll.ole32.CoTaskMemFree(ctypes.cast(value, ctypes.c_void_p))


def check_save_directory(directory):
    try:
        with TemporaryFile(dir=directory):
            pass
    except OSError as error:
        raise ValueError(f"Can’t save in {directory}. Choose a writable folder such as Downloads or Desktop.") from error


def default_save_directory():
    home = Path.home()
    downloads, desktop = home / "Downloads", home / "Desktop"
    if sys.platform == "win32":
        downloads = _windows_folder("374DE290-123F-4565-9164-39C4925E467B") or downloads
        desktop = _windows_folder("B4BFCC3A-DB2C-424C-B029-7FE99A87C641") or desktop
    for directory in (downloads, desktop, home):
        try:
            check_save_directory(directory)
        except ValueError:
            continue
        return directory
    return home


def _publish_pdf(source, destination, check_cancelled):
    # Stage on the destination volume so publishing is atomic.
    with TemporaryDirectory(prefix=".lecture-slide-", dir=destination.parent) as staging:
        staged = Path(staging) / "study.pdf"
        with source.open("rb") as original, staged.open("wb") as target:
            for chunk in iter(lambda: original.read(1024 * 1024), b""):
                check_cancelled()
                target.write(chunk)
        check_cancelled()
        if sys.platform == "win32":
            staged.rename(destination)
        elif sys.platform == "darwin":
            rename = ctypes.CDLL(None, use_errno=True).renamex_np
            rename.argtypes = (ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint)
            rename.restype = ctypes.c_int
            rename_exclusive = 0x00000004  # RENAME_EXCL from the macOS SDK
            if rename(os.fsencode(staged), os.fsencode(destination), rename_exclusive):
                error = ctypes.get_errno()
                raise OSError(error, os.strerror(error), destination)
        else:
            os.link(staged, destination)


class ProcessingCancelled(Exception):
    pass


def create_study_pdf(video, slides, transcript, model, destination, crop, pdf_crop, progress,
                     cancel_event=None, auto_pdf_crop=True, layout="separate", options=None):
    """Run the shared pipeline and save just the study PDF to the chosen path."""
    def check_cancelled():
        if cancel_event is not None and cancel_event.is_set():
            raise ProcessingCancelled

    check_cancelled()
    options = options if options is not None else LAYOUT_DEFAULTS[layout]
    if destination.exists():
        raise FileExistsError("That PDF already exists. Choose a new filename.")
    check_save_directory(destination.parent)
    with TemporaryDirectory(prefix="lecture-slide-") as workspace:
        workspace = Path(workspace)
        visual, speech, export = (workspace / name for name in ("slides", "speech", "export"))
        if auto_pdf_crop and pdf_crop is None:
            progress("Checking the PDF for slide margins…")
            pdf_crop = suggest_pdf_crop(video, slides, crop, check_cancelled)
        progress("Matching the video to your slides…")
        detect(Namespace(
            video=video, slides=slides, output_dir=visual, start=0, duration=None,
            sample_every=2, min_score=0.72, min_margin=0.015, crop=crop, pdf_crop=pdf_crop,
            mask=[], debug=False,
        ), check_cancelled)
        check_cancelled()
        progress("Finding when each transcript passage was spoken…")
        align_transcript(Namespace(
            video=video, transcript=transcript, model_dir=model, output_dir=speech,
            duration=None, language="en",
        ), check_cancelled)
        check_cancelled()
        progress("Creating your study PDF…")
        build_pdf(Namespace(
            slides=slides, transcript=transcript, slide_timeline=visual / "slide_timeline.json",
            transcript_timeline=speech / "transcript_timeline.json", output_dir=export,
            corrections=None, layout=layout, slide_percent=options.slide_percent,
            notes_font_size=options.font_size,
        ), check_cancelled)
        check_cancelled()
        alignment = json.loads((export / "alignment.json").read_text(encoding="utf-8"))
        assignments = alignment["assignments"]
        unmatched = sum(row["status"] == "unmatched" for row in assignments)
        _publish_pdf(export / "study.pdf", destination, check_cancelled)
    return unmatched, len(assignments)


class Desktop:
    def __init__(self, root):
        self.root = root
        self.queue = SimpleQueue()
        self.cancel_event = Event()
        self.busy = False
        self.destination = None
        self.inputs = {}
        self.status = tk.StringVar()
        self.layout = tk.StringVar(value=next(iter(_LAYOUT_OPTIONS)))
        self.layout_settings = LAYOUT_DEFAULTS.copy()
        self.layout_summary = tk.StringVar()
        self.refresh_layout_summary()
        self.model = tk.StringVar(value=str((Path.cwd() / ".models" / "base.en").resolve()))
        self.crops = {".mp4": None, ".pdf": None}
        self.auto_pdf_crop = True
        self.crop_job = None
        self.crop_labels = {".mp4": tk.StringVar(value="Full video frame"),
                            ".pdf": tk.StringVar(value="Automatic margins")}

        root.title("LectureSlide")
        root.minsize(620, 350)
        root.protocol("WM_DELETE_WINDOW", self.close)
        body = ttk.Frame(root, padding=24)
        body.pack(fill="both", expand=True)
        body.columnconfigure(1, weight=1)
        ttk.Label(body, text="Create a study PDF", font=("Helvetica", 20, "bold")).grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 16))
        for row, (label, extension) in enumerate(
            (("Lecture video", ".mp4"), ("Slide deck", ".pdf"), ("Transcript", ".txt")), 1
        ):
            value = tk.StringVar()
            self.inputs[extension] = value
            self.file_row(body, row, label, value, extension)

        ttk.Label(body, text="PDF layout").grid(row=4, column=0, sticky="w", padx=(0, 12))
        ttk.Combobox(body, textvariable=self.layout, values=tuple(_LAYOUT_OPTIONS), state="readonly").grid(
            row=4, column=1, columnspan=2, sticky="ew", pady=5)
        self.layout_controls = ttk.Frame(body)
        self.layout_controls.grid(row=5, column=1, columnspan=2, sticky="ew")
        ttk.Button(self.layout_controls, text="Preview and adjust…", command=self.preview_layout).pack(side="left")
        ttk.Label(self.layout_controls, textvariable=self.layout_summary).pack(side="left", padx=8)
        self.layout.trace_add("write", self.refresh_layout_summary)

        self.settings = ttk.LabelFrame(body, text="Matching settings", padding=12)
        self.settings.columnconfigure(1, weight=1)
        self.file_row(self.settings, 0, "Speech model", self.model, None)
        for row, (label, extension) in enumerate((("Video slide area", ".mp4"), ("PDF slide area", ".pdf")), 1):
            ttk.Label(self.settings, text=label).grid(row=row, column=0, sticky="w", padx=(0, 10))
            ttk.Label(self.settings, textvariable=self.crop_labels[extension]).grid(
                row=row, column=1, sticky="w", pady=4)
            ttk.Button(self.settings, text="Preview and select…",
                       command=lambda ext=extension: self.pick_crop(ext)).grid(row=row, column=2)
        ttk.Button(body, text="Matching settings", command=self.toggle_settings).grid(
            row=6, column=0, sticky="w", pady=(10, 4))
        self.settings.grid(row=7, column=0, columnspan=3, sticky="ew", pady=8)
        self.settings.grid_remove()

        actions = ttk.Frame(body)
        actions.grid(row=8, column=0, columnspan=3, sticky="w", pady=(16, 0))
        self.create_button = ttk.Button(actions, text="Create study PDF", command=self.create)
        self.create_button.pack(side="left")
        self.cancel_button = ttk.Button(actions, text="Cancel", command=self.cancel, state="disabled")
        self.cancel_button.pack(side="left", padx=(10, 0))
        self.open_button = ttk.Button(actions, text="Open PDF", command=self.open_pdf, state="disabled")
        self.open_button.pack(side="left", padx=10)
        self.progress = ttk.Progressbar(body, mode="indeterminate")
        self.progress.grid(row=9, column=0, columnspan=3, sticky="ew", pady=(12, 4))
        self.progress.grid_remove()
        ttk.Label(body, textvariable=self.status, wraplength=550).grid(
            row=10, column=0, columnspan=3, sticky="w", pady=(5, 0))

    def refresh_layout_summary(self, *_args):
        options = self.layout_settings[_LAYOUT_OPTIONS[self.layout.get()]]
        self.layout_summary.set(f"{options.slide_percent}% slide · {options.font_size} pt notes")

    def set_layout_options(self, layout, options):
        self.layout_settings[layout] = options
        self.refresh_layout_summary()

    def preview_layout(self):
        path = Path(self.inputs[".pdf"].get())
        if not path.is_file():
            self.status.set("Choose a slide deck before previewing the layout.")
            return
        layout = _LAYOUT_OPTIONS[self.layout.get()]
        try:
            LayoutPreview(self.root, path, layout, self.layout_settings[layout],
                          lambda options: self.set_layout_options(layout, options))
        except (OSError, ValueError, RuntimeError, tk.TclError) as error:
            self.status.set(f"Couldn’t open the PDF preview. {error}")

    def file_row(self, parent, row, label, variable, extension):
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", padx=(0, 12))
        ttk.Entry(parent, textvariable=variable, state="readonly").grid(row=row, column=1, sticky="ew", pady=5)
        ttk.Button(parent, text="Choose…", command=lambda: self.choose(variable, label, extension)).grid(
            row=row, column=2, padx=(8, 0))

    def choose(self, variable, label, extension):
        if extension:
            path = filedialog.askopenfilename(parent=self.root, title=f"Choose {label.lower()}",
                                              filetypes=[(label, f"*{extension}")])
        else:
            path = filedialog.askdirectory(parent=self.root, title="Choose the downloaded speech model folder")
        if path:
            changed = path != variable.get()
            if extension == ".pdf" and changed:
                self.use_automatic_margins()
            elif extension == ".mp4" and changed:
                self.set_crop(extension, None)
            variable.set(path)
            if extension == ".mp4" and changed:
                self.suggest_crop(Path(path))

    def set_crop(self, extension, crop, suggested=False):
        self.crops[extension] = crop
        if extension == ".pdf":
            self.auto_pdf_crop = False
        full = "Full video frame" if extension == ".mp4" else "Full PDF page"
        selection = "Suggested area" if suggested else "Custom area selected"
        self.crop_labels[extension].set(selection if crop else full)

    def use_automatic_margins(self):
        self.crops[".pdf"] = None
        self.auto_pdf_crop = True
        self.crop_labels[".pdf"].set("Automatic margins")

    def suggest_crop(self, path):
        result = SimpleQueue()
        self.crop_job = result
        self.status.set("Checking the video for a slide area…")

        def estimate():
            try:
                result.put(suggest_video_crop(path))
            except (OSError, ValueError, RuntimeError):
                result.put(None)

        def poll():
            if self.crop_job is not result:
                return
            try:
                crop = result.get_nowait()
            except Empty:
                self.root.after(100, poll)
                return
            self.crop_job = None
            self.set_crop(".mp4", crop, suggested=True)
            self.status.set("Suggested a video slide area. You can review it in Matching settings."
                            if crop else "Using the full video frame. You can adjust it in Matching settings.")

        Thread(target=estimate, daemon=True).start()
        self.root.after(100, poll)

    def pick_crop(self, extension):
        if extension == ".mp4" and self.crop_job is not None:
            self.status.set("Checking the video for a slide area…")
            return
        path = Path(self.inputs[extension].get())
        if not path.is_file():
            self.status.set("Choose the video or slide deck before adjusting its slide area.")
            return
        try:
            CropPicker(self.root, path, extension == ".mp4", self.crops[extension],
                       lambda crop: self.set_crop(extension, crop),
                       self.use_automatic_margins if extension == ".pdf" else None)
        except (OSError, ValueError, RuntimeError, tk.TclError) as error:
            self.status.set(f"Couldn’t open the slide preview. {error}")

    def toggle_settings(self):
        if self.settings.winfo_manager():
            self.settings.grid_remove()
        else:
            self.settings.grid()

    def create(self):
        if self.crop_job is not None:
            self.status.set("Checking the video for a slide area…")
            return
        for extension, value in self.inputs.items():
            if not value.get() or not Path(value.get()).is_file():
                self.status.set(f"Choose an existing {extension} input file.")
                return
        video, slides, transcript = (Path(self.inputs[ext].get()) for ext in (".mp4", ".pdf", ".txt"))
        model = Path(self.model.get())
        model_files = ("model.bin", "config.json", "tokenizer.json")
        if any(not (model / filename).is_file() for filename in model_files):
            self.status.set("Choose a downloaded speech model folder in Matching settings.")
            return
        crop, pdf_crop = self.crops[".mp4"], self.crops[".pdf"]
        layout = _LAYOUT_OPTIONS[self.layout.get()]
        options = self.layout_settings[layout]
        selected = filedialog.asksaveasfilename(
            parent=self.root, title="Save your study PDF", defaultextension=".pdf",
            initialdir=str(default_save_directory()),
            initialfile=f"{slides.stem}-study.pdf", filetypes=[("PDF", "*.pdf")],
            confirmoverwrite=False,
        )
        if not selected:
            return
        destination = Path(selected)
        if destination.exists():
            self.status.set("That file already exists. Choose a new PDF filename.")
            return
        try:
            check_save_directory(destination.parent)
        except ValueError as error:
            self.status.set(str(error))
            return
        self.busy = True
        self.cancel_event.clear()
        self.create_button.state(["disabled"])
        self.cancel_button.state(["!disabled"])
        self.status.set("Preparing your lecture…")
        self.progress.grid()
        self.progress.start(12)
        Thread(target=self.work, args=(video, slides, transcript, model, destination, crop, pdf_crop,
                                       self.auto_pdf_crop, layout, options),
               daemon=True).start()
        self.root.after(100, self.poll)

    def cancel(self):
        self.cancel_event.set()
        self.cancel_button.state(["disabled"])
        self.status.set("Stopping processing…")

    def work(self, video, slides, transcript, model, destination, crop, pdf_crop, auto_pdf_crop, layout, options):
        try:
            unmatched, total = create_study_pdf(
                video, slides, transcript, model, destination, crop, pdf_crop,
                lambda message: self.queue.put(("progress", message)), self.cancel_event, auto_pdf_crop,
                layout, options,
            )
        except ProcessingCancelled:
            self.queue.put(("cancelled", None))
        except Exception as error:
            self.queue.put(("error", str(error)))
        else:
            self.queue.put(("done", (destination, unmatched, total)))

    def poll(self):
        try:
            while True:
                kind, payload = self.queue.get_nowait()
                if kind == "progress":
                    if not self.cancel_event.is_set():
                        self.status.set(payload)
                    continue
                self.busy = False
                self.progress.stop()
                self.progress.grid_remove()
                self.create_button.state(["!disabled"])
                self.cancel_button.state(["disabled"])
                if kind == "error":
                    self.status.set(f"Couldn't create the study PDF. {payload}")
                elif kind == "cancelled":
                    self.status.set("Processing cancelled. Your files are still selected for another try.")
                else:
                    self.destination, unmatched, total = payload
                    self.open_button.state(["!disabled"])
                    note = f" {unmatched} of {total} passages are in the appendix." if unmatched else ""
                    if unmatched > total / 2:
                        note += " Check that the files are from the same lecture and review the slide areas."
                    self.status.set(f"Saved {self.destination.name}.{note}")
                return
        except Empty:
            self.root.after(100, self.poll)

    def open_pdf(self):
        try:
            if sys.platform == "win32":
                os.startfile(self.destination)
            else:
                command = "open" if sys.platform == "darwin" else "xdg-open"
                subprocess.Popen([command, str(self.destination)])
        except OSError as error:
            self.status.set(f"Open the PDF from {self.destination}. {error}")

    def close(self):
        if self.busy:
            if not self.cancel_event.is_set() and messagebox.askyesno(
                "LectureSlide", "Cancel the current export?", parent=self.root
            ):
                self.cancel()
        else:
            self.root.destroy()


def main():
    root = tk.Tk()
    Desktop(root)
    root.mainloop()
