# LectureSlide study PDF

**Author** Andy Zheng\
**Date** 2026-12-11

## Overview

A student checks a few slide assignments against the lecture recording before deciding whether to study from the exported PDF. Each original slide stays intact, at its original size and in deck order. Its notes start on the following page and use the supplied transcript's wording. An occasional sentence under the neighboring slide at a transition is acceptable. Every passage without a slide placement goes in a labeled appendix.

## Analysis

**What a spot-check can tell the student.** A sentence that straddles the change from slide 8 to slide 9 may reasonably sit under either. Several successive slides that all carry the previous slide's speech indicate a different problem. The reviewers propose a local report with the original slide number, thumbnail, playback time, exact passage, and reason for its placement. Early, middle, late, and flagged examples could be offered while letting the student choose any slide. An ordinary video player would suffice for the first trial. Preparing the examples takes work, and a sample leaves stretches unchecked. On a labeled excerpt, count isolated adjacent-slide errors separately from other wrong placements and sustained shifts. Give the number checked.

**What an appendix can hide.** A PDF could retain every word and still send most of the lecture to the appendix. Report how much text has a slide placement and how much remains unplaced. A flag and a destination serve different purposes. For example, a sentence placed on slide 8 can be flagged for inspection against slide 9. It still appears once. Before export, the reviewers propose checking that every source character belongs to exactly one span across the notes and appendix. Equal totals alone can conceal a missing passage and a duplicate of the same length.

**How to handle a second visit.** If the lecturer shows slides 8, 9, then 8 again, the study PDF groups both visits under slide 8. Keep their passages in speaking order under that slide, keep the complete chronology in the mapping, and preserve source order within the appendix. Retaining each visit's time gives the reviewer a way back to the recording. Optional visit labels on the notes would add layout and testing work, especially when timing is unknown.

**How corrections stay usable.** Two proposed design patterns build on the requirements. *Segmentation* keeps detected slide visits, source-text spans, and reviewed assignments separate. A correction can then change the preview and export without repeating video or speech analysis. The cost is keeping those records consistent. Use original deck page numbers for people, stable deck indices internally, and exact offsets into the identified source transcript. If the inputs change, flag corrections that can no longer be applied safely. *Preliminary action* prepares a few entries in the existing report that someone can check immediately. The cost is generating and maintaining the links between each entry, the recording time when known, and the displayed passage. The intended outcome is a student who can locate a suspected error, fix it once, and use the resulting PDF without checking every slide.

## Goals vs. Non-Goals

- **In scope.** Process one lecture locally. Compare frames to the deck, align the supplied TXT to the audio, and retain uncertain or unplaced passages for review. Export selectable notes, continuing onto extra pages when necessary. A slide without assigned speech stays in the deck with no blank notes page. Preserve the inputs.
- **Outside the MVP.** Generated summaries, rewritten medical terms, guaranteed word-level timing, a hosted service, and text inserted into slide whitespace. Tap-to-open annotations in Noteful are a post-MVP experiment.

## Alternatives Weighed

| Alternative | Disposition and reason |
| --- | --- |
| Use newly transcribed speech as study notes | Excluded by the wording requirement. Local speech recognition can still help estimate where words from the supplied TXT were spoken. |
| Assign low-evidence speech to the nearest slide | Excluded by the appendix requirement. An external clip or a slide missing from the PDF can leave speech without a valid destination. |
| Build synchronized playback for the initial spot-check | Andy confirmed that a recording timestamp he can jump to in his own player is enough for the MVP audit. |
| Put notes in sticky annotations | Deferred in the requirements. Whether Noteful opens and displays long annotations comfortably still needs a device test. |

## Key Decisions & Staging for Next Steps

The agreed reading format and the tolerance for isolated one-slide boundary errors guide the design. The diagnostic report supports optional spot-checks with the original slide number, the assigned passage, and an approximate timestamp in the source MP4 where available. During M1, the report can support the same check with the detected slide and its time range. Thumbnails, suggested samples, and visit labels remain proposals. The repository currently contains specifications and sample inputs. Alignment quality, runtime, and Noteful behavior remain unmeasured in this review.

1. **M1, slide timeline only.** Use MP4 and PDF. On an authorized, manually labeled 10–15-minute excerpt, measure stable-slide identification and transition timing, and inspect overlays, skips, and returns where present. Record elapsed time, peak memory, and temporary disk use before choosing performance shortcuts.
2. **M2–M3, transcript alignment and assignments.** Check passage timing and exact source recovery. Exercise missing slides, revisits, unplaced spans, and reassignment. Compare the proposed report with the recording to see whether a few checks expose a sustained offset and whether a correction survives re-export.
3. **M4–M5, export and local review.** Import a representative PDF into Noteful. Check slide order and size, selectable notes, continuation pages, final lines, and the appendix. Use what students find difficult in the CLI review to guide the local interface.

The design, codebase details, zoom-out, comprehension, implementation readiness, structural, and inventive catalyst reviewers each completed an independent brainstorm.
