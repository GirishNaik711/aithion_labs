# GEMINI.md - Aithon Platform Context

## Project Overview
Aithon Labs Content Operations Platform — a locally-run FastAPI + React video processing system with a 13-stage AI-assisted workflow pipeline, multi-variant clip rendering, and FCPXML export for DaVinci Resolve. Supports single-cam, 2-speaker interviews (multi-cam), and N-speaker Zoom gallery grids.

### Core Components
- **Backend**: FastAPI (Python 3.11+) managing data persistence (SQLite), AI workflows, and video processing.
- **Frontend**: React 19 application (Vite 8, TailwindCSS v4) for project management and video previewing.
- **AI Services**: Local face detection (YOLOv8n-face ONNX) as primary vision provider; external services (OpenAI GPT-4o, Whisper) via a provider abstraction layer.
- **Video Operations**: FFmpeg-based processing path with primary NCA Toolkit integration. Service layer in `backend/services/video/`.

---

## Architecture & Workflows

### 13-Stage Workflow Pipeline
`INGEST -> TRANSCRIBE -> REVIEW_TRANSCRIPTION(h) -> DETECT_FACES -> RECOMMEND_CLIPS -> REVIEW_CLIPS(h) -> GENERATE_HOOKS -> GENERATE_CAPTIONS -> REVIEW_CONTENT(h) -> RENDER_VARIANTS -> REVIEW_OUTPUT(h) -> EXPORT -> COMPLETE`

- **Engine** (`engine.py`): State machine managing Workflow/Step DB records.
- **Back-Navigation**: Supports navigating back to any previous human review stage (`navigate_to_stage`). When returning, auto-stages between the edit and the original return point can be optionally re-run (`return_from_navigation`).
- **Task Runner** (`task_runner.py`): Executes auto stages in the background; `resume_workflow()` continues after human review.
- **Session Coordinator** (`session_coordinator.py`): Handles multi-cam syncing (speaker-isolated views) and Zoom gallery grid isolation based on `RecordingSession` type.

### Face Detection & N-Speaker Support
- **Robustness**: Enforces 20% separation for Speaker B; median-aggregated positions for stability.
- **N-Speaker Mode**: Uses `grid_inference.py` to detect Zoom grids. Renderer uses "tile-scoped crops" to isolate speakers in their respective tiles.
- **Segmented Rendering**: `vertical`, `square`, and per-speaker variants use dynamic per-shot crops based on detected stable segments.

### AI Service Abstraction
Processors MUST use factory functions from `backend/services/ai/provider_factory.py` (`get_transcription_service()`, etc.). Every AI call must log usage via `CreditMonitor(db).log_usage()`.

---

## Key File Paths
- **Workflow Engine**: `backend/services/workflow/`
- **Processors**: `backend/services/workflow/processors/`
- **Session Coordinator**: `backend/services/workflow/session_coordinator.py`
- **Video Services**: `backend/services/video/`
- **Grid Inference**: `backend/utils/grid_inference.py`
- **Models/Schemas**: `backend/models/`, `backend/schemas/`
- **Frontend UI**: `frontend/src/pages/VideoPage.jsx`

---

## Key Rules & Conventions
- **Circular Imports**: `workflow/__init__.py` MUST import `task_runner` FIRST, then `processors`.
- **Media Ops**: Use `FFmpegWrapper` or the `services/video/` layer. No direct `subprocess.run()`.
- **Database**: Processors must call `db.commit()` explicitly; stages get fresh `SessionLocal()`.
- **Back-Navigation**: When in back-nav mode, the original `return_stage` is preserved to allow "cancelling" or re-navigating before final submission.
- **Recording Sessions**: `source_videos` with the same `session_id` are processed together by the coordinator. `camera_role` (e.g., `wide`, `speaker_1`) determines master/sub relationships.
- **Face Data**: JSON must contain `samples`, `summary`, and `segments` keys.
- **Speaker B**: Always the rightmost face (`faces[-1]`).
- **Captions**: Uses scaled font sizes based on crop height for consistent styling.
