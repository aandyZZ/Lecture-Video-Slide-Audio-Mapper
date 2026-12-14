# LectureSlide — Initial Requirements (MVP)

**Status:** Initial specification for a Codex-assisted implementation\
**Primary use case:** Dental/medical lecture study\
**Target:** Local, single-user Python application\
**Primary output:** PDF suitable for import into Noteful

## 1. Goal

Build an application that accepts (1) a downloadable lecture recording (`.mp4`), (2) the professor's slide deck (`.pdf`), and (3) a pre-existing plain-text transcript (`.txt`), then associates the professor's **original spoken transcript** with the corresponding PDF slides and exports a readable annotated PDF.

The source MP4 typically displays the lecture slides as the main image and a small professor/podium camera overlay. The provided PDF usually contains the same slides in the same order. The TXT transcript has **no timestamps**; it is mostly accurate, but some domain-specific dental/medical terms are mistranscribed. Some slides consist mostly or entirely of diagrams, clinical photos, or radiographs.

**Core design principle:** Use visual evidence from the video to identify displayed slides, and audio-based alignment to give the existing transcript timestamps. Do **not** rely on semantic matching or an LLM to guess which slide is displayed when direct visual evidence is available.

**Preservation principle:** The annotated output must preserve the original transcript wording, order, and content as faithfully as possible. Timestamp recovery, whitespace normalization for matching, and optional future corrections must not silently rewrite or discard source text.

## 2. MVP Scope

### In scope

- Accept one MP4, one PDF, and one UTF-8 TXT transcript for the same lecture.
- Identify slide appearances and approximate transitions in the MP4 by matching sampled video frames with PDF pages.
- Handle an unobtrusive picture-in-picture professor window or static overlay via a configurable crop/mask.
- Extract lecture audio and estimate timestamps for passages of the supplied TXT transcript.
- Combine slide intervals with transcript timings to assign transcript passages to slides.
- Preserve unassigned passages and mark uncertain matches for review.
- Export a PDF in deck order. Each original slide has its own page, followed by dedicated notes pages for its assigned transcript.
- Provide a command-line workflow first, then a packaged desktop app for selecting local files, generating a PDF, and optionally reviewing or correcting mappings. The desktop app must bundle its runtime so users can open it without installing Python or using a terminal.
- Store intermediate artifacts and diagnostic information to support debugging and re-running individual stages.
- Run locally without transmitting lecture content to cloud services by default.

### Explicitly out of scope for the MVP

- Chrome extension, SaaS hosting, accounts, login, or multi-user collaboration.
- AI-generated summaries, flashcards, quizzes, or study recommendations.
- Automatic rewriting, medical-term correction, diagnosis, or interpretation of radiographs.
- Inserting transcript text into whitespace on the original slides.
- Automated downloading from school websites, bypassing access restrictions, or handling DRM.
- Guaranteed perfect word-level timing or alignment in erroneous transcript sections.
- Live streaming / real-time transcription.

## 3. Assumptions and Constraints

1. The three files represent the **same lecture**.
2. PDFs are normally in the actual display order; slides are rarely skipped, reordered, or missing, but the system must not assume perfect correspondence.
3. The slide occupies most of the video frame and is sufficiently visible for image matching after cropping/masking the professor overlay.
4. The professor mostly presents slides sequentially, seldom revisits previous slides, and occasionally displays external video content.
5. The TXT transcript has no timecodes and may contain significant errors in specialized terms. It is considered the authoritative source of wording **for the output**, not a guaranteed verbatim reference for audio alignment.
6. The MP4 audio contains the speech that produced the supplied transcript.
7. The application processes one lecture at a time on commodity personal hardware. Runtime and resource usage must be measured, not assumed.
8. Some lecture content may contain patient images or sensitive information; process locally by default, do not upload or log source content unnecessarily, and do not include real patient data in tests or examples.
9. Noteful compatibility must be **tested with real imports**; do not claim verified compatibility based solely on PDF validity.

## 4. User Workflow

1. Select a lecture MP4, PDF slide deck, and TXT transcript.
2. Choose or preview the video slide crop/mask if automatic detection is insufficient.
3. Start processing; receive progress by stage.
4. Optionally audit a few slides by jumping to their timestamps in the original lecture recording and comparing what is shown and said with the generated mapping.
5. Optionally correct slide ranges and transcript assignments.
6. Export an annotated PDF and, optionally, the alignment JSON.
7. Import the PDF into Noteful to read/highlight/handwrite notes.

For the initial CLI, the equivalent workflow should be possible without a GUI.

## 5. Functional Requirements

### FR-01 — Input validation

- Validate file existence, supported extensions, PDF page count, MP4 readability, audio stream availability, and nonempty transcript.
- Provide actionable error messages for unsupported/corrupt files, missing audio, encoding errors, or mismatched inputs.
- Never overwrite originals. Keep all generated files under a user-chosen output directory.
- Where feasible, support selecting the video crop/mask via coordinates or a saved configuration.

### FR-02 — Video processing and slide detection

- Render each PDF page into a reference image using a consistent resolution and color space.
- Extract sampled MP4 frames at configurable intervals (initial default: 2 seconds, subject to testing).
- Normalize frame/PDF scale and aspect ratio; crop player borders and mask the professor overlay.
- Compare sampled frames against PDF page references using a configurable similarity method (e.g., perceptual hash, SSIM, or local feature matching). Do **not** assume plain image hash is sufficient for all cases.
- Prefer temporal consistency and mostly sequential progression, while permitting repeats, skipped slides, unmatched frames, and later corrections.
- Avoid interpreting animations, temporary overlays, external video playback, and transition effects as permanent slide changes.
- Refine suspected transitions with denser sampling near boundaries where feasible.
- Output intervals referencing **PDF page indices** with start/end times, match score, a quality/uncertainty flag, and evidence for debugging.
- Never silently force an unmatched frame/interval onto a PDF slide. Store it as `unmatched` when evidence is insufficient.

### FR-03 — Untimestamped transcript alignment

- Extract an appropriate speech audio track from MP4 using FFmpeg.
- Align the existing TXT transcript to the audio at least to **sentence/passage-level** granularity sufficient for assigning text to slides.
- Investigate forced-alignment tooling such as WhisperX, but verify whether the chosen implementation accepts a supplied transcript and how it behaves with mismatched words; do not treat a fresh ASR transcript as identical to the supplied TXT.
- If direct forced alignment is unreliable, permit a fallback: generate a timestamped ASR transcript locally and text-align it to the source TXT. Keep original-text offsets and maintain edit provenance.
- Handle transcript drift, speech pauses, omissions, transcription mistakes, and partially unalignable passages. Avoid inventing precise timestamps for unalignable words.
- Preserve the original transcript exactly in its source artifact; store normalized forms only as auxiliary matching data.
- Output ordered transcript segments with text spans/offsets into the source TXT, estimated start/end times where available, and quality flags.
- Any word-level timestamps beyond passage-level alignment are optional improvements, not MVP requirements.

### FR-04 — Timeline merging

- For each transcript segment with a valid time range, identify the slide interval(s) overlapping its spoken time.
- Apply a documented deterministic rule for passages that span slide changes (for example, sentence midpoint or maximum duration overlap). Make ambiguous boundary cases reviewable.
- Maintain transcript order. A slide may have multiple transcript passages; a passage may be marked as ambiguous/unmatched.
- Preserve transcript material spoken during non-slide content, missing PDF pages, and undetected intervals in an `unmatched` section.
- Detect gaps, non-monotonic transitions, unexpected skips, and low-quality alignment for manual review.
- Do **not** fabricate a meaningful confidence percentage. Retain raw match scores and explicit quality flags; only introduce calibrated confidence if validated against labeled data.
- Allow manual assignment/reassignment and ensure the exported artifacts reflect the corrections.

### FR-05 — Annotated PDF export

- Preserve each original slide's rendered content, aspect ratio, and deck order.
- In the separate-page layout, default to the original slide size and 12-point notes. Place the assigned transcript on the following page under **Notes for slide N**, using the original deck's slide number. Keep the source wording and passage order. An approximate lecture time range is optional.
- Default the desktop to the combined layout with 60% slides and 10-point notes. Use a common page size across this export, including slides without notes, continuation pages, and the appendix. Prefer sentence or paragraph boundaries when notes continue, with a small continuation label above the text and the same font size as the first notes page.
- In either layout, let users choose the slide and note sizes and preview their effect on a slide from the deck with sample text before processing.
- Use readable type, margins, and line spacing. When notes run long, continue on additional pages labeled with the same slide number before presenting the next slide.
- Example page sequence for two slides: **Slide 1 → Notes for slide 1 → Slide 2 → Notes for slide 2 → Notes for slide 2 (continued)**. A slide with no assigned transcript stays in the deck and needs no blank notes page.
- Provide a clearly labeled appendix for unmatched/uncertain text so no content is silently dropped.
- Preserve full Unicode text where practical and avoid requiring unavailable proprietary fonts.
- Produce a valid, searchable/text-selectable PDF for the inserted notes.
- Validate import and readability in Noteful using a representative output file.

### FR-06 — Review and corrections

- At minimum, provide machine-readable output (`alignment.json`) plus a reviewable human-readable diagnostic report.
- For M1, list each detected slide's original deck number and time range in the source MP4. Once transcript assignment is available, show the assigned passage with its estimated timestamp when known. Use elapsed recording time such as `00:12:42` so the user can jump there in their own video player. Playback in the review interface is outside the MVP.
- In the eventual local UI, show slide thumbnail, predicted video time range, transcript passage(s), match quality, and unmatched content.
- Permit manual editing of slide associations and boundaries without having to repeat all computationally expensive stages.
- Keep user corrections separate from automatic results so reprocessing does not silently overwrite them.

### FR-07 — Local execution and observability

- Provide a documented CLI and configuration options for sampling frequency, crop/mask, model/backend, output directory, and stage selection.
- Log stage names, elapsed times, summary counts, and actionable errors, but not full transcript/patient information by default.
- Cache extracted frames/slide references/alignment artifacts when practical so stages can be rerun independently.
- Provide a reproducible setup procedure and clearly describe large model downloads and hardware requirements.
- Avoid network calls by default. If a dependency requires downloading model weights during setup, disclose that explicitly and support a previously downloaded local model.

## 6. Intermediate Data Contract

Use a versioned JSON schema (illustrative shape; refine before implementation):

```json
{
  "schema_version": "0.1",
  "source_files": {
    "video": "lecture.mp4",
    "slides": "lecture.pdf",
    "transcript": "lecture.txt"
  },
  "slide_intervals": [
    {
      "pdf_page_index": 6,
      "start_seconds": 760.0,
      "end_seconds": 985.0,
      "match_score": 0.87,
      "status": "matched"
    }
  ],
  "transcript_segments": [
    {
      "segment_id": "seg-001",
      "source_start_char": 1200,
      "source_end_char": 1368,
      "start_seconds": 772.4,
      "end_seconds": 800.8,
      "alignment_status": "aligned"
    }
  ],
  "assignments": [
    {
      "segment_id": "seg-001",
      "pdf_page_index": 6,
      "status": "assigned",
      "method": "maximum_overlap"
    }
  ],
  "unmatched_intervals": [],
  "review_flags": []
}
```

Notes:

- PDF page indices are **zero-based** in data, while user-facing slide labels are one-based.
- `source_start_char` / `source_end_char` must identify the exact substring in the original TXT; define a consistent end-exclusive convention.
- Use `null` for unknown timestamps or slide IDs rather than fabricated values.
- Intervals are half-open `[start_seconds, end_seconds)` whenever applicable.
- For a missing slide shown in the video, there is no valid `pdf_page_index`; capture it as unmatched rather than inventing a PDF reference.
- Raw scores are **not** probabilities unless calibrated.
- Record detected intervals, raw alignments, user corrections, and final assignments separately as the schema matures.

## 7. Edge Cases and Required Behaviors

| Situation | Required behavior |
|---|---|
| Professor picture-in-picture blocks part of slide | Mask/crop overlay or lower match quality; allow user crop configuration |
| A PDF slide is skipped in the recording | No invented transcript assignment; indicate not shown |
| Recording contains an extra slide absent from PDF | Mark interval and associated speech unmatched; retain speech in appendix |
| Professor revisits a slide | Represent multiple intervals for the same PDF page |
| Professor plays an external YouTube/video clip | Flag nonmatching interval; do not force to a nearby slide |
| Image-only dental slide | Use direct visual frame-to-PDF matching; no mandatory text extraction |
| Medical term mistranscribed in TXT | Preserve TXT verbatim; mark alignment uncertainty; no silent correction |
| Sentence crosses a slide transition | Use documented assignment rule; flag ambiguous case |
| Slide has too much text to fit | Add continuation pages without truncation |
| Video audio absent or unreadable | Fail transcript-alignment stage clearly; retain earlier-stage results |
| No confident slide match | Save unmatched interval and require review, rather than silently guessing |
| Lecture contains patient-identifiable material | Keep local; do not send to external service by default |

## 8. Technical Direction (Initial, Not Mandatory)

- **Language:** Python 3.11+ (confirm compatibility with alignment libraries).
- **Video/audio:** FFmpeg and OpenCV.
- **PDF reference rendering/export:** PyMuPDF.
- **Audio/text alignment:** Investigate WhisperX or another local forced-alignment method; fallback to local ASR + ordered text alignment as needed.
- **Data/schema:** Python dataclasses or Pydantic with JSON serialization.
- **Testing:** pytest with generated/synthetic fixtures and manually labeled lecture samples.
- **CLI:** argparse or Typer.
- **Local UI (later):** Streamlit is an acceptable prototype choice.

Keep the core pipeline UI-independent, with separate modules for video extraction, slide matching, transcript alignment, timeline merge, and export. Prefer simple, explainable algorithms over introducing an LLM, vector database, distributed queue, or cloud service without demonstrated need.

Suggested layout (adjust if justified):

```text
lecture-slide/
├── src/lecture_slide/
│   ├── video/
│   ├── slides/
│   ├── transcript/
│   ├── alignment/
│   ├── export/
│   └── cli.py
├── tests/
├── samples/              # synthetic/authorized test data only
├── pyproject.toml
├── README.md
└── REQUIREMENTS.md
```

## 9. Development Milestones and Acceptance Criteria

### M1 — Slide detection (implement first)

**Deliverable:** CLI accepting MP4 + PDF, producing slide interval JSON and diagnostics.

**Acceptance:** On a representative, manually labeled lecture segment, correctly identify displayed PDF pages during most stable slide intervals; report mismatches, transition error, and unmatched intervals. Verify that picture-in-picture masking works. Do not hard-code a high accuracy claim before benchmarking.

### M2 — Transcript/audio alignment

**Deliverable:** CLI accepting MP4 + TXT, producing timestamped source-text segments with alignment status.

**Acceptance:** Maintain exact recoverability of source TXT. On a manually labeled sample, measure passage boundary timing errors and identify misaligned sections (especially dental terms). Do not replace source wording with new ASR output.

### M3 — Timeline merge

**Deliverable:** JSON mapping transcript segments to slides, including explicit unmatched and review flags.

**Acceptance:** Verify ordering, skipped/missing/repeated slides, boundary-crossing sentences, and zero-loss transcript coverage; all source text must remain either assigned or explicitly unmatched.

### M4 — PDF generation

**Deliverable:** Annotated, readable PDF using original slide content and complete source transcript.

**Acceptance:** Import a representative PDF into Noteful and swipe through it. Verify that each slide occupies its own page and that all its notes, including continuation pages, precede the next slide. Confirm that the notes are readable, selectable, and complete, including the final line on each page.

### M5 — Minimal local UI

**Deliverable:** A packaged local desktop app that accepts three files through drag-and-drop or file pickers, shows processing progress, and saves the study PDF to a user-chosen location. Provide optional mapping review, corrections, and diagnostic export.

**Acceptance:** On clean Apple-silicon macOS and x64 Windows environments, open the app, select three local files, and create and open a study PDF without a separate Python installation, terminal commands, or handling JSON. The CLI remains available for development and testing.

## 10. Evaluation Plan

Before optimizing, obtain an authorized representative sample lecture containing both text-heavy and image-heavy dental slides. Manually label a manageable 10–15-minute segment:

- Which PDF page is displayed at selected video timestamps.
- Actual slide transition timestamps.
- Approximate transcript passage boundaries and relevant source-text spans.
- Any missing slides, external videos, or uncertain sections.

Track at minimum:

- **Slide identification accuracy:** correct page on labeled stable-frame samples.
- **Transition error:** absolute timing difference between predicted and labeled transitions.
- **Transcript alignment error:** timestamp errors for sampled passages.
- **Coverage:** fraction of original transcript characters accounted for in assigned or unmatched output (target: 100% retained, including whitespace/punctuation in source reconstruction).
- **Unmatched/review rate:** amount of content requiring human correction.
- **Performance:** wall-clock runtime and peak RAM for a typical lecture on test hardware.
- **PDF quality:** visual inspection for legibility, overflow, and Noteful import.

Report measured results; do not claim production reliability from a single synthetic fixture.

## 11. Implementation Instructions for Codex

1. **Read this document first.** Treat it as the product intent, and explicitly identify missing dependencies or assumptions.
2. **Start with M1 only.** Do not build the entire application or a polished GUI in the first pass.
3. Implement a minimal CLI for MP4/PDF slide timeline extraction with a small, testable internal architecture.
4. Provide unit tests with synthetic slide images and video samples where possible. Avoid bundling proprietary lecture recordings or sensitive patient content.
5. Make cropping/masking and sampling interval configurable. Save debug frames and match diagnostics behind an opt-in flag.
6. Document setup, commands, known limitations, and observed benchmark results in `README.md`.
7. After M1, assess results against a real authorized sample and improve it before proceeding to M2.
8. For subsequent stages, preserve exact original transcript text and never hide uncertainty.
9. Make pragmatic choices. Prefer working, inspectable solutions over unnecessary abstraction.
10. If there is an implementation conflict between this document and observed real data, describe the tradeoff and propose a narrow change rather than silently changing product requirements.

## 12. Open Questions (Do Not Block M1)

- What video resolutions and typical lecture lengths need to be supported?
- Is the professor overlay always in the same corner and location?
- Does the video show slide animations or on-screen annotations frequently?
- Does the TXT contain paragraph breaks, speaker labels, or punctuation consistently?
- Is preserving the **exact transcript text** sufficient, or should there eventually be optional suggested medical terminology corrections alongside it?
- What hardware (OS, CPU/GPU, RAM) should be the primary test target?

## 13. Post-MVP Follow-up — Tap-to-open notes in Noteful

Evaluate an optional export layout that embeds each slide's transcript in a PDF sticky-note annotation. On an iPad, download the **Sticky note annotation** file from the [sample PDF page](https://spytm.com/sample-files/pdf/comments-annotations), import it into Noteful, and tap the icon. Record the Noteful version and whether the comment opens, shows its text, and can be dismissed. If that works, repeat with a multi-paragraph lecture passage and check that the final paragraph is reachable and comfortable to read. Compatibility is unverified. This experiment can wait until after the slide-and-notes MVP ships.

---

**MVP definition of done:** A user supplies MP4 + PDF + TXT, reviews a generated mapping with uncertainty explicitly exposed, and exports a legible Noteful-importable PDF in which the professor's original transcript is associated with the correct slide wherever the evidence permits, without losing unmatched text.
