# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Aithon Labs Content Operations Platform — a locally-run FastAPI + React video processing system with a 13-stage AI-assisted workflow pipeline (4 human review checkpoints), multi-variant clip rendering, and FCPXML export for DaVinci Resolve. Support for standard 2-speaker interviews and N-speaker Zoom gallery grids (Phase 2).

**Tech Stack:** Python 3.11+, FastAPI, SQLAlchemy, SQLite, React 19, Vite 8, TailwindCSS v4, TanStack React Query v5, React Router v7, FFmpeg, OpenAI (GPT-4o, Whisper), ONNX (YOLOv8n-face).

## Commands

### Backend
```bash
# Activate venv
.\venv\Scripts\Activate.ps1   # Windows
source venv/bin/activate       # POSIX

# Run backend
uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000

# Run tests
pytest tests/ -v
```

### Frontend
```bash
cd frontend
npm install
npm run dev      # Dev server on :5173
```

## Architecture

### Workflow Pipeline
13 stages defined in `backend/services/workflow/stages.py`. AUTO stages are run by `task_runner.py` via registered processors. HUMAN stages pause for review.
**Back-Navigation**: The engine supports navigating back to previous human review stages to edit and optionally re-run downstream auto-stages.

**Stages:** INGEST -> TRANSCRIBE -> REVIEW_TRANSCRIPTION(h) -> DETECT_FACES -> RECOMMEND_CLIPS -> REVIEW_CLIPS(h) -> GENERATE_HOOKS -> GENERATE_CAPTIONS -> REVIEW_CONTENT(h) -> RENDER_VARIANTS -> REVIEW_OUTPUT(h) -> EXPORT -> COMPLETE

### N-Speaker & Grid Support
- **N-Speaker Mode**: Triggered by `is_multi_speaker=1` on `SourceVideo`.
- **Grid Inference**: `backend/utils/grid_inference.py` detects Zoom-style layouts (e.g. 2x2, 3x3).
- **Tile-Scoped Crops**: Renderer scopes crops to inferred grid tiles to isolate speakers.
- **Session Coordinator**: `session_coordinator.py` handles cross-video multi-cam sync and gallery rendering. Videos with the same `session_id` are coordinated based on session type (`multi_cam` or `zoom_gallery`) and `camera_role` (e.g., `wide`, `speaker_1`).

### Face Detection & Robustness
- **Detection**: `detect_faces.py` uses YOLOv8n-face ONNX. Assigns Speaker A (left) and Speaker B (right).
- **Robustness**: Enforces 20% separation ratio between A and B; uses median aggregation and outlier filtering for stable coords.
- **Rendering**: `render_variants.py` uses dynamic segmented rendering (per-shot crop) for vertical/square variants. Falls back to defensive 75% width crop if Speaker B detection is suspect.

### Video Service Layer
`backend/services/video/` wraps FFmpeg/NCA operations:
- `metadata.py` (extract_video_metadata)
- `cropper.py` (crop_and_scale)
- `cutter.py` (cut_segment)
- `captioner.py` (add_captions with scaled fonts)
- `thumbnail.py` (extract_frame)

### Storage Layout
`projects/{brand-slug}/{project-slug}/{source,metadata,clips,exports}/`

## Key File Paths

| Area | Path |
|------|------|
| Workflow Engine | `backend/services/workflow/engine.py` |
| Task Runner | `backend/services/workflow/task_runner.py` |
| Processors | `backend/services/workflow/processors/` |
| Session Coord | `backend/services/workflow/session_coordinator.py` |
| Face Detector | `backend/utils/face_detector.py` |
| Grid Inference | `backend/utils/grid_inference.py` |
| Crop Calculator | `backend/utils/crop_calculator.py` |
| Video Services | `backend/services/video/` |
| Models / Schemas | `backend/models/`, `backend/schemas/` |
| Frontend API | `frontend/src/lib/api.js` |
| Main UI | `frontend/src/pages/VideoPage.jsx` |

## Key Rules

- Every processor calling an AI service must log usage via `CreditMonitor(db).log_usage()`.
- Circular import discipline: `workflow/__init__.py` imports `task_runner` first, then `processors`.
- All media operations MUST use `FFmpegWrapper` or the `services/video/` wrappers.
- Face data JSON must contain `samples`, `summary`, `segments`, and optional `tile_bounds`.
- Speaker B is always the rightmost face (`faces[-1]`).
- Use `get_transcription_service()` and `get_text_generation_service()` from `provider_factory.py`.
- Dynamic segmented rendering applies to `vertical`, `square`, and all `speaker_*` variants.
- Back-Navigation state is handled via `return_stage` in the DB; preserve this original state if already in back-nav mode when modifying logic.
