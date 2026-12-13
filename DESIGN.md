# LectureSlide design

Start with M1, a local Python CLI that takes a lecture MP4 and its PDF slide deck and reports which original slide was visible at each point in the recording. The full MVP is a local desktop app that takes the recording, deck, and transcript and produces a slide-and-notes PDF. The CLI remains available for development and testing. The product requirements and the EGM brainstorm are available in [REQUIREMENTS.md](./REQUIREMENTS.md) and [concepts_brief.md](./concepts_brief.md).

## Desktop app experience

1. Open **LectureSlide** from Applications.
2. Drag the lecture recording, slide PDF, and transcript into their labeled fields, or browse to select them. The app reads those files directly from the computer.
3. Click **Create study PDF** and choose where to save it. Show progress in plain language as the app matches slides, times the transcript, and writes the PDF.
4. Click **Open PDF** when the run finishes. If some speech could not be placed, tell the user it appears in the appendix. Offer **Review alignment** for an optional spot-check. Show slide numbers, passages, and timestamps the user can jump to in their video player.

If an input is unreadable or the destination cannot be written, identify the affected file and explain what the user can change. Keep the selected inputs available for retry. JSON and debug artifacts sit behind an explicit diagnostics action in the desktop app. The default deliverable is the PDF.

## Desktop packaging

Target Apple-silicon macOS and 64-bit Windows on Intel or AMD. Package the Python runtime and native dependencies with the app so a user can launch it without installing Python or using a terminal. Reuse the same pipeline from the desktop app and CLI. Run processing outside the UI thread so the window remains responsive. Choose a cross-platform desktop toolkit and packager after small packaging tests confirm the video, PDF, and alignment dependencies launch on both targets.

Once the alignment backend is selected, decide whether to bundle its model or make it available through a clearly labeled one-time setup step. If setup downloads weights, disclose the download size and offer a previously downloaded model as the requirements specify. Lecture files stay local throughout processing.

### Cross-platform testing

- Develop locally on the Mac. Set up CI to run the same Python tests on macOS and Windows as soon as the slide detection CLI exists. Include fixture paths with spaces and Unicode characters and confirm the CLI writes to a user-selected output directory on both platforms.
- Build the macOS bundle on macOS and the Windows package on an x64 Windows runner. Use synthetic lecture inputs for automated tests and exercise the packaged processing entry point on each target. Keep a downloadable build for hands-on testing.
- Before release, test the Windows package on a clean x64 Windows VM or PC with no separately installed Python. A remote VM can be operated from the development Mac. Open the app, drag in the files, create and open the PDF, and try an invalid file and retry. Repeat the clean-install workflow on Apple-silicon macOS. Check platform signing and installation behavior before distribution.

## M1 workflow

Proposed command:

```sh
lecture-slide detect-slides --video testAudio.mp4 --slides testSlides.pdf \
  --output-dir ./output/m1 --sample-every 2
```

The command reports progress by stage and writes these outputs under the chosen directory:

- **`slide_timeline.json`** contains slide appearances, unmatched intervals, and the settings used. It is the input to the later transcript assignment stage.
- **`slide_report.md`** shows each appearance in time order with the original slide number, estimated start and end times, and flags. It also lists deck pages with no detected appearance. The timestamps are elapsed recording time, so a student can jump to them in any video player. For a stable slide, use a confirmed sample inside the interval as the suggested audit timestamp.
- **Debug artifacts** are opt-in via `--debug`. They include sampled images and per-sample candidate scores. Store these locally under the output directory. Routine logs contain elapsed times and counts.

Allow an optional start time and duration for excerpt testing. Keep timestamps relative to the original recording. Accept one optional crop rectangle in source-frame pixels and repeatable mask rectangles in the same coordinate system. The crop removes player borders, and the masks exclude the professor overlay from comparison. Validate rectangles against the decoded frame dimensions and report actionable input errors. M1 needs a readable video stream and a nonempty PDF. Audio validation belongs to the transcript alignment stage.

Use a fresh or empty output directory. Reserve it against concurrent runs, write results using temporary files in that directory, and publish the timeline JSON last so it serves as the completion marker. On failure, report what went wrong and leave source files intact.

## Slide detection

1. Render each deck page with PyMuPDF. Decode the video in presentation order and sample using presentation timestamps relative to the video start. Use PyAV for decoding and OpenCV for image preparation. Start with a two-second sampling interval and retain each selected frame's actual timestamp. Fail with an actionable message if reliable timing cannot be recovered.
2. Crop the video to the visible slide rectangle. Convert frames and page renders to a consistent grayscale raster size. Preserve aspect ratio and fit the page into the comparison area. Exclude padding and apply the same overlay mask to both sides of the comparison. Report configuration problems when too little visible area remains.
3. Compare each frame against every page at a reduced resolution. Start with masked structural similarity (SSIM) and exclude masked neighborhoods from the score. Keep the best and runner-up scores. Require both a minimum score and a minimum lead to accept a page. Expose both thresholds and the matcher through CLI settings as implementations become available. Record the active method and thresholds. Tune defaults against labeled examples. Near-identical pages may remain unmatched.
4. Accept stable runs with support from two consecutive qualifying samples as an initial rule. Use nearby samples for context around transient transitions and keep sustained weak evidence explicitly unmatched. Allow skipped pages and multiple appearances of an earlier page. A slide order hint can be evaluated later if the visual baseline needs it.
5. Estimate a transition between two supported states at the midpoint of the last sample supporting the earlier state and the first supporting the later one. Record the observed bracket so a reader can see its precision. Keep ambiguous gaps unmatched when the evidence cannot support a direct transition. If timing error matters on the labeled excerpt, test denser sampling inside transition brackets before changing whole-lecture sampling.

The two-sample rule can miss brief appearances, and the global matcher assumes the crop can place lecture frames and PDF pages into comparable geometry. Use the benchmark to decide whether shorter sampling or an additional feature-based matcher earns its complexity.

## Timeline contract

Use versioned JSON with the analyzed start and end time, source filenames, page count, detection settings, and ordered `slide_intervals`. Each interval contains `pdf_page_index`, `start_seconds`, `end_seconds`, `status`, `match_score`, and boundary evidence when available. Use zero-based indices in JSON and one-based slide numbers in the report. Intervals are half-open and together cover the analyzed window without overlaps. Use a null page index for unmatched intervals and a null score where unavailable. Scores describe image similarity and carry no probability interpretation.

Keep the CLI, PDF rendering and frame sampling, matching, interval assembly, and report writing separate enough to test and reuse. The matcher produces evidence per frame. The interval assembler owns temporal rules. Later stages consume the timeline through its documented JSON contract.

## Verification

- Generate a small PDF and MP4 fixture featuring a known slide sequence, an overlay, a skipped page, a revisit, and sustained non-slide content. Test crop and mask application, repeated page indices, unmatched coverage, and source-relative timestamps for an excerpt. Cover near-identical pages and invalid inputs separately.
- Label a 10–15-minute authorized excerpt independently of the detector. Measure accuracy on stable samples and count wrong and unmatched results separately. Measure transition error for correctly identified transitions and count missed and extra transitions. Compare an overlay example with and without a mask.
- Record the configuration, labeled sample count, runtime, peak memory, and any limits in the README. Spot-check the report in an ordinary video player. The acceptance target is correct identification on most labeled stable frames and visible diagnostics for the remaining cases. The sample results will guide any tighter target.

## Later milestones

M2 estimates timestamps for passages of the supplied TXT. Keep exact source offsets and use local speech recognition or alignment only to estimate when a passage was spoken. M3 assigns passages by overlap with known slide intervals, flags unclear boundaries, and retains unmatched passages. Validate that every original text span has exactly one destination. Keep manual corrections available for re-export.

M4 exports original slide pages in deck order, with searchable notes and any continuation pages immediately after the associated slide. Preserve unplaced transcript text in the appendix. Test readability and text selection by importing an actual PDF into Noteful. M5 adds a local interface for the same pipeline and optional review. Tap-to-open PDF notes remain a post-MVP experiment.
