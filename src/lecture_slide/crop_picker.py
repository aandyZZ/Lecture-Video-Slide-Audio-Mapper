"""Preview the slide area and convert a drawn box to source coordinates."""

from dataclasses import dataclass
from math import floor
import tkinter as tk
from tkinter import ttk

import av
import cv2
import numpy as np
import pymupdf


@dataclass
class Preview:
    pixels: np.ndarray
    width: int
    height: int


def video_preview(path, seconds):
    with av.open(str(path)) as video:
        if not video.streams.video:
            raise ValueError("The recording has no video stream.")
        stream = video.streams.video[0]
        duration = (float(stream.duration * stream.time_base) if stream.duration is not None
                    else (video.duration or 0) / av.time_base)
        seconds = min(15, duration / 3) if seconds is None else seconds
        origin = float((stream.start_time or 0) * stream.time_base)
        if seconds:
            video.seek(int((origin + seconds) / stream.time_base), stream=stream)
        last = None
        for frame in video.decode(stream):
            last = frame
            if frame.time is not None and frame.time >= origin + seconds:
                break
        if last is None:
            raise ValueError("Could not read a preview frame from the recording.")
        return Preview(last.to_ndarray(format="bgr24"), last.width, last.height), seconds, duration


def pdf_preview(path, page_number):
    with pymupdf.open(path) as document:
        if document.needs_pass or not len(document):
            raise ValueError("The slide PDF must be unlocked and contain at least one page.")
        page = document[page_number - 1]
        scale = min(800 / page.rect.width, 540 / page.rect.height)
        pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csRGB)
        rgb = np.frombuffer(pixmap.samples, np.uint8).reshape(pixmap.height, pixmap.width, 3)
        return Preview(rgb[:, :, ::-1], floor(page.rect.width), floor(page.rect.height)), len(document)


def source_box(points, display_size, source_size):
    display_width, display_height = display_size
    width, height = source_size
    ax, ay, bx, by = points
    left, right = sorted(round(max(0, min(display_width, x)) * width / display_width) for x in (ax, bx))
    top, bottom = sorted(round(max(0, min(display_height, y)) * height / display_height) for y in (ay, by))
    return left, top, right - left, bottom - top


class CropPicker:
    def __init__(self, parent, path, is_video, initial, on_apply, on_automatic=None):
        if is_video:
            preview, position, total = video_preview(path, None)
            label = "Draw around the slide. Leave out the presenter camera and black bars."
            title = "Select the slide in the video"
        else:
            preview, total = pdf_preview(path, 1)
            position = 1
            label = "Draw around the slide content inside the PDF page margins."
            title = "Select the slide on the PDF page"

        self.path = path
        self.is_video = is_video
        self.crop = initial
        self.on_apply = on_apply
        self.start = None
        self.window = tk.Toplevel(parent)
        self.window.title(title)
        self.window.transient(parent)
        self.window.grab_set()
        self.window.bind("<Escape>", lambda _event: self.window.destroy())
        body = ttk.Frame(self.window, padding=16)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text=label).pack(anchor="w", pady=(0, 8))

        controls = ttk.Frame(body)
        controls.pack(fill="x", pady=(0, 8))
        self.position = tk.DoubleVar(master=self.window, value=position)
        if is_video:
            ttk.Label(controls, text="Video time (seconds)").pack(side="left", padx=(0, 8))
            ttk.Spinbox(controls, from_=0, to=max(0, total), increment=15,
                        width=8, textvariable=self.position).pack(side="left")
        else:
            ttk.Label(controls, text=f"PDF page (1–{total})").pack(side="left", padx=(0, 8))
            ttk.Spinbox(controls, from_=1, to=total, width=8, format="%.0f",
                        textvariable=self.position).pack(side="left")
        self.total = total
        ttk.Button(controls, text="Show preview", command=self.refresh).pack(side="left", padx=8)

        self.canvas = tk.Canvas(body, highlightthickness=0, cursor="crosshair")
        self.canvas.pack()
        self.canvas.bind("<ButtonPress-1>", self.begin)
        self.canvas.bind("<B1-Motion>", self.drag)
        self.canvas.bind("<ButtonRelease-1>", self.finish)
        self.status = tk.StringVar(master=self.window)
        ttk.Label(body, textvariable=self.status, wraplength=610).pack(anchor="w", pady=(6, 0))
        actions = ttk.Frame(body)
        actions.pack(fill="x", pady=(10, 0))
        ttk.Button(actions, text="Use full frame" if is_video else "Use full page",
                   command=lambda: self.apply(None)).pack(side="left")
        if on_automatic:
            def reset():
                on_automatic()
                self.window.destroy()

            ttk.Button(actions, text="Use automatic margins", command=reset).pack(side="left", padx=8)
        ttk.Button(actions, text="Cancel", command=self.window.destroy).pack(side="right")
        self.apply_button = ttk.Button(actions, text="Use selected area", command=lambda: self.apply(self.crop))
        self.apply_button.pack(side="right", padx=8)
        self.render(preview)

    def refresh(self):
        try:
            position = self.position.get()
            if self.is_video and 0 <= position <= self.total:
                preview, _, _ = video_preview(self.path, position)
            elif not self.is_video and position.is_integer() and 1 <= position <= self.total:
                preview, _ = pdf_preview(self.path, int(position))
            else:
                self.status.set("Enter a time or page within the range shown.")
                return
            self.render(preview)
            self.status.set("")
        except (OSError, ValueError, tk.TclError, pymupdf.FileDataError) as error:
            self.status.set(f"Couldn’t show that preview. {error}")

    def render(self, preview):
        height, width = preview.pixels.shape[:2]
        scale = min(800 / width, 540 / height, 1)
        size = (round(width * scale), round(height * scale))
        reduced = cv2.resize(preview.pixels, size, interpolation=cv2.INTER_AREA)
        ok, encoded = cv2.imencode(".png", reduced)
        if not ok:
            raise ValueError("Couldn’t create a slide preview.")
        self.image = tk.PhotoImage(master=self.window, data=encoded.tobytes(), format="png")
        self.display_size = size
        self.source_size = (preview.width, preview.height)
        self.canvas.configure(width=size[0], height=size[1])
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, image=self.image, anchor="nw")
        self.draw_saved_box()

    def draw_box(self, points):
        self.canvas.delete("area")
        self.canvas.create_rectangle(*points, outline="#188cdd", width=3, tags="area")

    def draw_saved_box(self):
        self.canvas.delete("area")
        self.apply_button.state(["!disabled"] if self.crop else ["disabled"])
        if self.crop:
            x, y, w, h = self.crop
            sx = self.display_size[0] / self.source_size[0]
            sy = self.display_size[1] / self.source_size[1]
            self.draw_box((x * sx, y * sy, (x + w) * sx, (y + h) * sy))

    def begin(self, event):
        self.start = event.x, event.y

    def drag(self, event):
        if self.start is not None:
            self.draw_box((*self.start, event.x, event.y))

    def finish(self, event):
        if self.start is None:
            return
        points = (*self.start, event.x, event.y)
        self.start = None
        if min(abs(points[0] - points[2]), abs(points[1] - points[3])) >= 8:
            self.crop = source_box(points, self.display_size, self.source_size)
        self.draw_saved_box()

    def apply(self, crop):
        self.on_apply(crop)
        self.window.destroy()
