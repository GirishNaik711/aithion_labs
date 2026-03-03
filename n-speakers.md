N-Speaker Variant Rendering — Walkthrough
Summary
Implemented N-speaker variant rendering for multi-speaker videos (Zoom calls, 3+ person interviews). When a video is uploaded with the "Multi-speaker" toggle enabled, the system now detects all N speakers, renders per-speaker crop variants (vertical + square, raw + captioned), organizes them into speaker sub-folders, and includes all speaker tracks in the FCPXML export.


Changes Made
Phase 1: Data Model

Phase 1: Data Model

File and change.

source_video.py
Added is_multi_speaker column (SQLite integer boolean)
database.py
Added idempotent migration for the new column
video.py
Added is_multi_speaker: bool to response schema
videos.py
Added is_multi_speaker query param to upload endpoint.

Phase 2: Face Detection

detect_faces.py

_build_summary()
 now produces per-speaker median coords via 
_build_per_speaker_summary()
. 
_build_segments()
 produces per-speaker segment data via 
_build_per_speaker_segment()
. Both gated behind is_multi_speaker flag. 30% appearance threshold filters transient detections.

Phase 3: Render Variants


File	Change
crop_calculator.py
Added 
get_speaker_variant_specs(index)
 → {speaker_N_vertical, speaker_N_square}


render_variants.py
Extracted _render_single_variant() . Added N-speaker branch: builds dynamic variant list from face data, creates speaker_N/ sub-folders, renders vertical+square per speaker. Added 
_get_speaker_n_face_coords() for face coord lookup.


Phase 4: Export & Frontend

File

timeline_builder.py
build_tracks()now discovers N-speaker variant types dynamically from DB, extracted _build_track_clips() helper

api.js
uploadVideo() accepts isMultiSpeaker param, passes as query string

ProjectPage.jsx
Added "Multi-speaker (Zoom, 3+ people)" checkbox toggle in upload area



Output Structure (N-Speaker Mode)
clip_01_0m00s_0m30s/v1/
├── raw.mp4
├── full_frame.mp4
├── vertical.mp4, square.mp4
├── speaker_1/
│   ├── vertical.mp4, vertical_captioned.mp4
│   ├── square.mp4, square_captioned.mp4
│   └── vertical_thumb.jpg, square_thumb.jpg
├── speaker_2/
│   └── ...
└── speaker_3/
    └── ...


Test Results
212/215 tests pass. The 3 failures are pre-existing TestSubmitReview issues (API signature mismatch in engine.py) — completely unrelated to N-speaker changes.

Key test areas verified:

✅ Crop calculator (all 27 tests including VARIANT_SPECS validation)
✅ FCPXML generator (all structure and resource tests)
✅ API endpoints (brands, projects, videos, clips, credits, workflows)
✅ Workflow engine and stages
✅ Backward compatibility (existing 2-speaker path untouched)


When is_multi_speaker=False (default), zero code paths are changed:
_build_summary() and _build_segments() produce identical output 
render_variants uses the same speaker_a/speaker_b logic
timeline_builder uses the same TRACK_ORDER list
Frontend upload behaves identically (checkbox defaults to unchecked)