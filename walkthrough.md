# Aithon Labs Platform — Full Project Walkthrough

## Overview

Aithon Labs is a **locally-run Content Operations Platform** for AI-assisted video processing. It combines a **FastAPI** backend with a **React 19** frontend to deliver a 13-stage workflow pipeline that takes a raw video from upload through transcription, face detection, clip selection, hook/caption generation, multi-variant rendering, and FCPXML export for **DaVinci Resolve**.

---

## Architecture Diagram

```mermaid
graph TD
    subgraph Frontend["Frontend (React 19 + Vite 8)"]
        APP["App.jsx (Router)"]
        PAGES["6 Pages: Brands → Projects → Videos → Workflow → Credits → Sessions"]
        API_JS["api.js (Axios, 38 exports)"]
    end

    subgraph Backend["Backend (FastAPI + Python 3.11)"]
        MAIN["main.py (FastAPI app)"]
        ROUTERS["7 API Routers"]
        subgraph Workflow["Workflow Engine"]
            STAGES["stages.py (13 stages)"]
            ENGINE["engine.py (State machine)"]
            RUNNER["task_runner.py (Processor registry)"]
            BG["background.py (Async launcher)"]
        end
        PROCESSORS["8 Auto Processors"]
        subgraph AI["AI Services"]
            BASE_AI["base.py (ABCs)"]
            FACTORY["provider_factory.py"]
            OPENAI["OpenAI (Whisper, GPT-4o, Vision)"]
            ONNX["YOLOv8n-face ONNX"]
        end
        subgraph Media["Video/Media"]
            FFMPEG["FFmpegWrapper"]
            VID_OPS["VideoOperations"]
            CROP["crop_calculator.py"]
            FACE["face_detector.py"]
        end
        subgraph Export["Export"]
            FCPXML["FCPXMLGenerator (v1.11)"]
            TIMELINE["TimelineBuilder"]
        end
        subgraph Storage["Storage"]
            FM["FileManager"]
            PR["PathResolver"]
        end
        DB["SQLite (12 ORM models)"]
    end

    APP --> API_JS --> MAIN
    MAIN --> ROUTERS --> Workflow
    RUNNER --> PROCESSORS
    PROCESSORS --> AI
    PROCESSORS --> Media
    PROCESSORS --> Export
    PROCESSORS --> DB
    FM --> DB
```

---

## Tech Stack

| Layer | Technology |
|-------|-----------|
| **Backend** | Python 3.11+, FastAPI, SQLAlchemy 2.0, Pydantic v2, pydantic-settings |
| **Database** | SQLite (`data/aithon.db`), foreign keys enabled via PRAGMA |
| **AI/ML** | OpenAI API (GPT-4o, Whisper-1), YOLOv8n-face ONNX (local), OpenCV |
| **Media** | FFmpeg (subprocess via `FFmpegWrapper`), optional NCA Toolkit (Docker/HTTP) |
| **Frontend** | React 19, Vite 8, TailwindCSS v4, TanStack Query v5, React Router v7, Axios |
| **Export** | FCPXML v1.11 for DaVinci Resolve |

---

## Backend Structure

### Entry Point — `backend/main.py`

- Creates the FastAPI app with lifespan handler (calls `init_db()` on startup)
- Configures CORS from `settings.ALLOWED_ORIGINS`
- Registers all 7 API routers + the NCA file server router separately
- Health check at `GET /api/health`

### Configuration — `backend/config.py`

Uses `pydantic-settings.BaseSettings` with `.env` file support. Key settings:
- `DATABASE_URL`, `PROJECTS_ROOT_PATH`, `OPENAI_API_KEY`
- `AI_TRANSCRIPTION_PROVIDER` / `AI_TEXT_PROVIDER` / `AI_VISION_PROVIDER` (all defaulting to `"openai"` except Vision → `"onnx"`)
- `PROCESSING_BACKEND` (default `"nca"`)

### Database — `backend/database.py`

- SQLite with `check_same_thread=False`, foreign keys enforced via PRAGMA
- `SessionLocal` sessionmaker, `get_db()` dependency for API routes
- `init_db()` runs `Base.metadata.create_all()` + idempotent ALTER TABLE migrations for recording session columns

### 12 ORM Models — `backend/models/`

| Model | Key Fields |
|-------|-----------|
| `Brand` | name, slug |
| `BrandPreference` | clip duration min/max, caption style fields |
| `Project` | brand_id, name, slug |
| `SourceVideo` | project_id, file metadata, transcript fields, session/camera fields |
| `Clip` | source_video_id, start/end times, AI-generated content, speaker detection |
| `ClipVariant` | clip_id, variant_type, crop params, file paths |
| `Workflow` | source_video_id, current_stage, status |
| `WorkflowStep` | workflow_id, stage, status, timing |
| `APIUsage` | provider, service, model, cost tracking |
| `Preset` | brand_id, reusable configuration |
| `Export` | source_video_id, export file paths |
| `RecordingSession` | project_id, multi-camera session management |

**Cascade chain:** Brand → Projects → SourceVideos → Clips → ClipVariants

---

## 13-Stage Workflow Pipeline

Defined in `backend/services/workflow/stages.py` as `STAGE_PIPELINE`:

```
INGEST → TRANSCRIBE → REVIEW_TRANSCRIPTION(H) → DETECT_FACES → RECOMMEND_CLIPS →
REVIEW_CLIPS(H) → GENERATE_HOOKS → GENERATE_CAPTIONS → REVIEW_CONTENT(H) →
RENDER_VARIANTS → REVIEW_OUTPUT(H) → EXPORT → COMPLETE
```

- **8 AUTO** stages run processors sequentially
- **4 HUMAN** stages pause the workflow for review

### Engine — `backend/services/workflow/engine.py`

`WorkflowEngine` is the state machine that manages workflow lifecycle:
- `create_workflow()` → creates Workflow + all 13 WorkflowStep records
- `start_step()` / `complete_step()` / `fail_step()` → step status transitions
- `advance()` → moves to next stage; pauses at human stages
- `submit_review()` → marks review complete but does **NOT** advance (advancement handled by `resume_workflow`)
- `get_workflow_status()` → full status with all step details

### Task Runner — `backend/services/workflow/task_runner.py`

- `@register_processor(WorkflowStage.X)` decorator registers async processor functions
- `run_workflow()` → while-loop executing stages with fresh `SessionLocal()` per iteration
- `resume_workflow()` → completes review step, advances, then continues `run_workflow()`
- Each processor receives `(source_video_id, workflow_id, db)`

### 8 Auto Processors

| Stage | Processor | What It Does |
|-------|----------|-------------|
| **INGEST** | `processors/ingest.py` | Extracts video metadata (ffprobe/NCA), updates SourceVideo |
| **TRANSCRIBE** | `processors/transcribe.py` | Chunks audio (10-min), Whisper transcription, generates SRT |
| **DETECT_FACES** | `processors/detect_faces.py` | YOLOv8n-face ONNX, 2s sampling, segments, speaker validation |
| **RECOMMEND_CLIPS** | `processors/recommend_clips.py` | GPT-4o analyzes transcript → 3-5 clip recommendations |
| **GENERATE_HOOKS** | `processors/generate_hooks.py` | GPT-4o generates attention-grabbing hooks per clip |
| **GENERATE_CAPTIONS** | `processors/generate_captions.py` | GPT-4o generates caption text per clip |
| **RENDER_VARIANTS** | `processors/render_variants.py` | Renders 5-7 crop variants per clip with per-shot dynamic crops |
| **EXPORT** | `processors/export.py` | Generates FCPXML v1.11 for DaVinci Resolve |

---

## AI Service Layer

### Abstraction — `backend/services/ai/base.py`

4 abstract base classes + data classes:
- `TranscriptionService` → `transcribe(audio_path) → TranscriptResult`
- `TextGenerationService` → `generate()`, `generate_hooks()`, `generate_captions()`, `recommend_clips()`
- `VisionService` → `detect_faces()`, `analyze_frame()`
- Data: `TranscriptSegment`, `TranscriptResult`, `FaceDetectionResult`, `TextGenerationResult`

### Factory — `backend/services/ai/provider_factory.py`

Three factory functions return the correct implementation based on config:
- `get_transcription_service()` → `OpenAITranscriptionService`
- `get_text_generation_service()` → `OpenAITextGenerationService`
- `get_vision_service()` → `OpenAIVisionService` or `ONNXFaceDetectionService`

---

## Face Detection & Dynamic Cropping

### Face Detector — `backend/utils/face_detector.py`

- Uses YOLOv8n-face ONNX at `backend/ai_models/yolov8n-face.onnx`
- `detect_faces_in_frame()` → returns faces sorted left→right
- Speaker A = `faces[0]` (leftmost), Speaker B = `faces[-1]` (rightmost, handles 3+ faces)

### DETECT_FACES Processor

- Samples frames every 2 seconds (minimum 4 samples)
- Speaker_b validation: `MIN_SPEAKER_SEPARATION_RATIO = 0.20`
- Builds: `samples` (raw per-frame data), `summary` (median-aggregated), `segments` (time-grouped by face stability)
- Output: `metadata/{video_id}_faces.json` with 3 top-level keys

### Crop Calculator — `backend/utils/crop_calculator.py`

- `calculate_crop()` centers horizontally on face (nose tip), anchors eyes at 30% headroom vertically
- `VARIANT_SPECS`: full_frame(1920×1080), vertical(1080×1920), square(1080×1080), speaker_a/b(1080×1920), square_a/b(1080×1080)

### Render Variants Processor

- **Dynamic per-shot crop** for `square` and `vertical`: finds overlapping face segments, renders each piece with its own crop, concatenates
- **Static crop** for `full_frame`, `speaker_a`, `speaker_b`
- Generates clip SRT (time-shifted), captioned variants with brand style
- Folder naming: `clip_NN_XmYYs_XmYYs/vN/`

---

## FCPXML Export

- `backend/services/export/fcpxml_generator.py` → `FCPXMLGenerator` creates v1.11 XML for DaVinci Resolve
- `backend/services/export/timeline_builder.py` → builds multi-track timelines (Full Frame → Vertical → Square → Speaker A → Speaker B)

---

## Storage Layout

```
projects/{brand-slug}/{project-slug}/
├── source/       # Original uploaded videos
├── clips/        # Cut clips with variant folders
├── versions/     # Versioned outputs
├── exports/      # FCPXML and final files
└── metadata/     # Face data JSON, transcripts
```

Managed by `backend/services/storage/file_manager.py` with slug-based folder creation.

---

## API Layer

7 routers registered in `backend/api/__init__.py`, all prefixed `/api/`:

| Router | Endpoints |
|--------|----------|
| `brands.py` | CRUD brands + preferences + presets |
| `projects.py` | CRUD projects under brands |
| `videos.py` | Upload, get, transcript, clips for videos |
| `workflows.py` | Start workflow, submit review, get status |
| `clips.py` | Get/update clips, approve/reject, get variants |
| `credits.py` | Credit usage dashboard data |
| `recording_sessions.py` | Multi-camera session management |

Plus NCA file server at `/files/{path}` (registered separately in `main.py`).

---

## Frontend

### Routing — `frontend/src/App.jsx`

| Route | Page | Description |
|-------|------|-------------|
| `/` | `BrandsPage` | List/create/delete brands |
| `/brands/:brandId` | `BrandDetailPage` | Brand detail, projects, preferences |
| `/projects/:projectId` | `ProjectPage` | Project detail, video list, upload |
| `/videos/:videoId` | `VideoPage` | **Main workflow UI** with 4 review stages |
| `/credits` | `CreditsPage` | Credit usage dashboard |
| `/sessions/:sessionId` | `SessionPage` | Multi-camera recording session |

### VideoPage — `frontend/src/pages/VideoPage.jsx` (543 lines)

The most complex page with 8 colocated sub-components:
- `WorkflowPanel` — displays pipeline progress with stage indicators
- `TranscriptReview` — transcript review/edit interface
- `ClipSelectionReview` — approve/reject clip recommendations
- `ContentReview` / `ContentClipCard` — edit hooks and captions
- `OutputReview` / `OutputClipCard` — review rendered variants
- `ClipCard` — shared clip display component

Polling: workflow at 3s, clips at 5s intervals.

### API Client — `frontend/src/lib/api.js` (38 exports)

Centralized Axios client (`baseURL: /api`). All frontend API calls go through named exports.

### Design Theme
Dark mode: `bg-gray-950` (main), `bg-gray-900` (cards/nav), `border-gray-800`, indigo accents.

---

## Testing

14 test files in `tests/`:

| File | Coverage |
|------|---------|
| `conftest.py` | In-memory SQLite, fixtures, mock services |
| `test_api_brands.py` | Brand CRUD endpoints |
| `test_api_clips.py` | Clip endpoints |
| `test_api_credits.py` | Credit usage endpoints |
| `test_api_projects.py` | Project endpoints |
| `test_api_videos.py` | Video upload/metadata |
| `test_api_workflows.py` | Workflow start/review |
| `test_crop_calculator.py` | Crop calculation logic |
| `test_fcpxml_generator.py` | FCPXML output validation |
| `test_media_utils.py` | ffprobe metadata (mocked) |
| `test_smoke.py` | Basic smoke tests |
| `test_workflow_engine.py` | WorkflowEngine state machine |
| `test_workflow_stages.py` | Stage pipeline ordering |

Run: `pytest tests/ -v`

---

## Key Rules & Conventions

1. **Circular import discipline**: `workflow/__init__.py` imports `task_runner` first, then `processors`
2. **Fresh DB sessions**: Each processor stage gets a fresh `SessionLocal()`; explicit `db.commit()` required
3. **AI via factory only**: Never instantiate `AsyncOpenAI` directly — use `provider_factory.py`
4. **FFmpeg via wrapper only**: All media calls through `FFmpegWrapper.run_command()`
5. **Credit logging**: Every AI call must log usage via `CreditMonitor(db).log_usage()`
6. **Face data format**: Always 3 keys: `samples`, `summary`, `segments`
7. **Speaker_b = faces[-1]**: Rightmost face, never `faces[1]`
8. **submit_review ≠ advance**: Review submission does NOT advance; `resume_workflow` does
9. **New processors**: Must be imported in `processors/__init__.py`
10. **New routers**: Must be added to `api/__init__.py`'s `all_routers`
