"""Adjust the PDF layout and preview it without timing a lecture."""

import tkinter as tk
from tkinter import ttk

import pymupdf

from .export import FONT_SIZE_RANGE, SLIDE_PERCENT_RANGE, LayoutOptions, preview_layout


_SHORT = (
    "Start with the main idea on the slide and explain it in your own words. Notice how the diagram "
    "groups related concepts and which details support the central point. Compare the example with "
    "the earlier definition, then check where the two differ. During review, return to the original "
    "slide to confirm the order of the steps and the labels that explain each part."
)
_LONG = "\n\n".join((_SHORT,) + (
    "Work through the example one step at a time. The first step establishes what is already known, "
    "while the second identifies the information needed to move forward. The last step brings those "
    "observations together. If you cannot explain why a particular detail matters, look at where it "
    "appears in the figure and how the lecturer connects it to the result.",
    "A useful comparison starts with what the examples share. Then look at the feature that sets "
    "them apart and ask whether that feature changes the outcome. The explanation becomes easier "
    "to remember when you can give a reason for the difference. Write down the reason in a short "
    "sentence, then return to the figure to verify that your description agrees with the labels.",
    "Pay attention to the order in which the information is presented. A detail that seems minor "
    "at the start can be important later in the example. If the conclusion feels abrupt, go back "
    "to the point where the lecturer introduces the next step. Check which observation supports "
    "the transition and which details are background for the example.",
    "When you return to the material later, try explaining the figure before reading the accompanying "
    "notes. Describe the relationships you see and the result you would expect. Compare your "
    "explanation with the notes afterward. Keep track of any step you skipped, especially if it "
    "changes how the result should be interpreted or why the example was included.",
    "For a longer explanation, connect each paragraph to a distinct part of the example. One paragraph "
    "can establish the setting, another can describe what changes, and a final paragraph can explain "
    "the result. Separating those steps helps a reader find their place again when the explanation "
    "continues onto another page. The notes should read in the same order as the lecture.",
    "At the end of this section, compare the final example with the original diagram. Notice which "
    "steps appear in both and which depend on the starting conditions. Summarize the difference with "
    "a concrete example of your own. Leave the source material available so you can check the "
    "terminology and the details when you review this slide again.",
    "Review the example once more using only the slide as a prompt. If you can reconstruct the "
    "explanation in order, compare your version with the notes and mark one detail worth revisiting. "
    "If a step remains unclear, locate it in the lecture rather than trying to infer the missing "
    "explanation from the diagram alone. Keep the question with the relevant slide.",
))


class LayoutPreview:
    def __init__(self, parent, slide_path, layout, options, on_apply):
        self.deck = pymupdf.open(slide_path)
        if self.deck.needs_pass or not len(self.deck):
            self.deck.close()
            raise ValueError("The slide PDF must be unlocked and contain at least one page.")

        self.preview = None
        self.refresh_job = None
        self.draw_job = None
        self.page_index = 0
        self.current_slide = None
        self.layout = layout
        self.options = options
        self.on_apply = on_apply
        self.window = tk.Toplevel(parent)
        self.window.title("Preview PDF layout")
        self.window.transient(parent)
        self.window.grab_set()
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.window.bind("<Escape>", lambda _event: self.close())
        self.window.geometry(f"{min(840, self.window.winfo_screenwidth() - 64)}x"
                             f"{min(740, self.window.winfo_screenheight() - 96)}")
        self.window.minsize(560, 420)

        self.slide_percent = tk.StringVar(self.window, value=str(options.slide_percent))
        self.font_size = tk.StringVar(self.window, value=str(options.font_size))
        self.slide_number = tk.StringVar(self.window, value="1")
        self.sample = tk.StringVar(self.window, value="Short notes")
        self.zoom = tk.BooleanVar(self.window)
        self.status = tk.StringVar(self.window)
        self.page_label = tk.StringVar(self.window)

        body = ttk.Frame(self.window, padding=16)
        body.pack(fill="both", expand=True)
        size_controls = ttk.Frame(body)
        size_controls.pack(fill="x", pady=(0, 8))
        for label, variable, limits in (
            ("Slide size (%)", self.slide_percent, SLIDE_PERCENT_RANGE),
            ("Notes font (pt)", self.font_size, FONT_SIZE_RANGE),
            ("Slide number", self.slide_number, (1, len(self.deck))),
        ):
            ttk.Label(size_controls, text=label).pack(side="left", padx=(0, 5))
            ttk.Spinbox(size_controls, textvariable=variable, from_=limits[0], to=limits[1],
                        width=5).pack(side="left", padx=(0, 14))

        sample_controls = ttk.Frame(body)
        sample_controls.pack(fill="x", pady=(0, 8))
        ttk.Combobox(sample_controls, textvariable=self.sample, values=("Short notes", "Long notes"),
                     state="readonly", width=13).pack(side="left")
        ttk.Label(sample_controls, text="Sample text for layout preview").pack(side="left", padx=8)
        ttk.Checkbutton(sample_controls, text="Zoom in", variable=self.zoom,
                        command=self.schedule_draw).pack(side="right")

        viewer = ttk.Frame(body)
        viewer.pack(fill="both", expand=True)
        viewer.rowconfigure(0, weight=1)
        viewer.columnconfigure(0, weight=1)
        self.canvas = tk.Canvas(viewer, background="#d9dde1", highlightthickness=0)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        vertical = ttk.Scrollbar(viewer, orient="vertical", command=self.canvas.yview)
        horizontal = ttk.Scrollbar(viewer, orient="horizontal", command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        self.canvas.bind("<Configure>", lambda _event: self.schedule_draw())
        self.canvas.bind("<MouseWheel>", self.scroll)

        controls = ttk.Frame(body)
        controls.pack(fill="x", pady=(8, 0))
        self.previous = ttk.Button(controls, text="Previous", command=lambda: self.move(-1))
        self.previous.pack(side="left")
        ttk.Label(controls, textvariable=self.page_label).pack(side="left", padx=8)
        self.next = ttk.Button(controls, text="Next", command=lambda: self.move(1))
        self.next.pack(side="left")
        self.apply_button = ttk.Button(controls, text="Use these settings", command=self.apply)
        self.apply_button.pack(side="right")
        ttk.Button(controls, text="Cancel", command=self.close).pack(side="right", padx=8)
        ttk.Label(body, textvariable=self.status).pack(anchor="w")
        for variable in (self.slide_percent, self.font_size, self.slide_number, self.sample):
            variable.trace_add("write", self.schedule_refresh)
        self.schedule_refresh()

    def schedule_refresh(self, *_args):
        if self.refresh_job is not None:
            self.window.after_cancel(self.refresh_job)
        self.apply_button.state(["disabled"])
        self.refresh_job = self.window.after(120, self.refresh)

    def refresh(self):
        self.refresh_job = None
        try:
            slide_size, font_size = int(self.slide_percent.get()), int(self.font_size.get())
            number = int(self.slide_number.get())
        except ValueError:
            self.status.set("Enter whole numbers for slide size, notes font, and slide number.")
            return
        try:
            options = LayoutOptions(slide_size, font_size)
            if not 1 <= number <= len(self.deck):
                raise ValueError(f"Enter a slide number between 1 and {len(self.deck)}.")
            text = _LONG if self.sample.get() == "Long notes" else _SHORT
            rendered = preview_layout(self.deck, number - 1, text, self.layout, options)
            updated = pymupdf.open(stream=rendered, filetype="pdf")
        except (OSError, ValueError, RuntimeError) as error:
            self.status.set(str(error))
            return
        if self.preview is not None:
            self.preview.close()
        self.preview = updated
        self.page_index = min(self.page_index, len(updated) - 1) if number == self.current_slide else 0
        self.current_slide = number
        self.options = options
        self.status.set("")
        self.apply_button.state(["!disabled"])
        self.schedule_draw()

    def schedule_draw(self):
        if self.draw_job is not None:
            self.window.after_cancel(self.draw_job)
        self.draw_job = self.window.after(50, self.draw)

    def draw(self):
        self.draw_job = None
        if self.preview is None:
            return
        page = self.preview[self.page_index]
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        fit = min(max(1, width - 20) / page.rect.width, max(1, height - 20) / page.rect.height)
        scale = fit * 1.8 if self.zoom.get() else fit
        pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale))
        self.image = tk.PhotoImage(master=self.window, data=pixmap.tobytes("png"), format="png")
        x, y = max(10, (width - pixmap.width) // 2), max(10, (height - pixmap.height) // 2)
        self.canvas.delete("all")
        self.canvas.create_image(x, y, image=self.image, anchor="nw")
        self.canvas.configure(scrollregion=(0, 0, max(width, x + pixmap.width + 10),
                                            max(height, y + pixmap.height + 10)))
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)
        label = f"Page {self.page_index + 1} of {len(self.preview)}"
        if self.layout == "separate":
            label += " · Slide" if self.page_index == 0 else " · Notes"
        self.page_label.set(label)
        self.previous.state(["!disabled"] if self.page_index else ["disabled"])
        self.next.state(["!disabled"] if self.page_index + 1 < len(self.preview) else ["disabled"])

    def move(self, step):
        if self.preview is not None and 0 <= self.page_index + step < len(self.preview):
            self.page_index += step
            self.schedule_draw()

    def scroll(self, event):
        self.canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")
        return "break"

    def apply(self):
        self.on_apply(self.options)
        self.close()

    def close(self):
        for job in (self.refresh_job, self.draw_job):
            if job is not None:
                self.window.after_cancel(job)
        if self.preview is not None:
            self.preview.close()
        self.deck.close()
        self.window.destroy()
