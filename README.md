# Lecture-Video-Slide-Audio-Mapper

LectureSlide is a local tool for building a study PDF from a lecture recording, slide deck, and transcript. It detects the displayed slides, estimates when each passage was spoken, and exports a PDF with notes after each slide. See the [requirements](./REQUIREMENTS.md) and [design](./DESIGN.md) for packaging and later milestones.

## Run the desktop prototype

After installing local alignment support and downloading the model using the setup below, launch the window from the repository:

```sh
uv run --no-sync lecture-slide-desktop
```

Choose the MP4, PDF, and TXT using the file pickers. Click **Create study PDF**, choose a save location, and click **Open PDF** when it finishes. Click **Cancel** during processing to stop the current run and keep your inputs selected. The app runs locally and writes the PDF to the location you choose.

The desktop defaults to **Slide and notes on the same page** with 60% slides and 10-point notes. **Separate slide and notes pages** starts with full-size slides and 12-point notes. In either layout, select **Preview and adjust** to try different sizes using a slide from your deck and short or long sample notes. **Use these settings** applies your choices to the selected layout. In the combined layout, every page has the same dimensions, and continuation pages use a small header. The CLI accepts `--slide-percent` and `--notes-font-size` for either `export-pdf --layout` option.

LectureSlide looks at several video frames and suggests a slide area when their edges agree. In **Matching settings**, choose **Preview and select** to see and adjust the suggested box. If the video layout is unclear, the app starts with the full frame. For decks with printed margins, **Automatic margins** tries to match the video against several distinct PDF slides before applying a shared crop. The PDF preview lets you draw your own crop, use the full page, or restore automatic margins. Use the video time or PDF page controls to see a more representative slide before drawing. The default model folder is `.models/base.en` relative to the directory where you launch the app. The prototype launches through the development Python environment. The packaged macOS and Windows apps are a separate milestone.

## Run the M1 prototype

Install uv for development, then run:

```sh
uv sync --locked --python 3.12
uv run lecture-slide detect-slides --video lecture.mp4 --slides slides.pdf --output-dir output/audit
```

Use a new or empty output directory. Open `slide_report.md` for slide numbers and suggested timestamps to check in your video player. `slide_timeline.json` holds the interval data for later pipeline stages.

- `--start` and `--duration` select an excerpt in seconds. Report times still refer to the original recording.
- `--crop X,Y,WIDTH,HEIGHT` selects the slide region in video pixels. A repeatable `--mask X,Y,WIDTH,HEIGHT` excludes overlays in original video coordinates.
- `--pdf-crop X,Y,WIDTH,HEIGHT` removes printed margins from the comparison references, using PDF points from the top left of each page.
- `--sample-every` changes the two-second default. Brief appearances can be missed because the prototype requires two adjacent qualifying frames.
- `--debug` saves sampled images and the scores against each deck page. Keep diagnostic images local when using a private lecture.

When the full-page match is uncertain, the detector can compare the visible details of a partially revealed slide against the deck. It extends a later confirmed match backward by up to 30 seconds only when at least two consecutive samples clearly favor the same page. The slide audit identifies intervals that include this evidence.

## Trial on the supplied lecture

```sh
uv run lecture-slide detect-slides --video testAudio.mp4 --slides testSlides.pdf --duration 600 --crop 0,90,960,540 --pdf-crop 10,87,775,436 --output-dir output/lecture-audit
```

On the development Mac, the first ten minutes took 6.2 seconds to process after the CLI loaded. The detector classified 300 frames against 58 pages and reported ten slide appearances. The crops were selected by inspecting this recording and deck. The same excerpt without crops was unmatched. These are exploratory results before a labeled timing and accuracy benchmark. PyAV and OpenCV currently emit a duplicate AVFoundation class warning on macOS during CLI startup.

## Verification

Run `uv run --no-sync pytest -q` after setup. The synthetic fixtures cover masking, ambiguous candidates, revisits, missing pages, unknown intervals, and the CLI with paths containing spaces and Unicode. The repository includes a GitHub Actions workflow for macOS and Windows.

## Align the transcript and export the study PDF

Install local alignment support and download the English model once. This setup downloads model weights. The alignment command reads them from disk and processes the lecture locally.

```sh
uv sync --locked --python 3.12 --extra alignment
uv run --no-sync hf download Systran/faster-whisper-base.en config.json model.bin tokenizer.json vocabulary.txt --local-dir .models/base.en
```

Run slide detection for the full recording without `--duration` and save it to `output/slides-full`. Use the appropriate crop settings for the recording and deck. Then run:

```sh
uv run --no-sync lecture-slide align-transcript --video lecture.mp4 --transcript lecture.txt --model-dir .models/base.en --output-dir output/transcript-full
uv run --no-sync lecture-slide export-pdf --slides slides.pdf --transcript lecture.txt --slide-timeline output/slides-full/slide_timeline.json --transcript-timeline output/transcript-full/transcript_timeline.json --output-dir output/study
```

Open `study.pdf` in the export directory. It contains the original slides at their original sizes, searchable notes after each slide with assigned text, and an appendix for unmatched passages. Use `study_audit.txt` to compare any passage with the original recording. The optional `--corrections` argument accepts a JSON file with `source_transcript_sha256` copied from `alignment.json` and a `slide_numbers` object mapping segment IDs to one-based slide numbers or null for the appendix. Export to a fresh directory when applying corrections.

The aligner uses recognized words as anchors and keeps exact character offsets into the supplied UTF-8 transcript. Assignment requires one slide to cover more than half a passage's estimated time. If no single slide qualifies, the passage goes to the appendix. Changes in page layout can reflow spaces and line breaks in the PDF. The mapping preserves all original characters through its source offsets.

On the supplied lecture, the full local audio run took 98 seconds and recovered estimated times for 384 of 393 passages. The exported PDF contains 58 original slides, 59 notes pages, and one unmatched appendix page. The audit has 378 assigned passages and 15 in the appendix. The original slide renders and extracted notes text were checked programmatically. The passage timing still needs manual spot-checks, and a Noteful import remains unverified.
