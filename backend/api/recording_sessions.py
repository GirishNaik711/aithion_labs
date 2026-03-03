import os
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, BackgroundTasks
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from typing import Optional, List

from backend.database import get_db
from backend.models.recording_session import RecordingSession
from backend.models.source_video import SourceVideo
from backend.models.clip import Clip
from backend.models.workflow import Workflow
from backend.models.export import Export
from backend.models.project import Project
from backend.schemas.recording_session import RecordingSessionCreate, RecordingSessionResponse
from backend.schemas.video import VideoResponse
from backend.services.storage.file_manager import FileManager
from backend.services.workflow.engine import WorkflowEngine
from backend.services.workflow.background import start_workflow_background, start_session_coordinator_background

router = APIRouter(prefix="/api", tags=["recording-sessions"])
file_manager = FileManager()


@router.post("/recording-sessions", response_model=RecordingSessionResponse)
def create_recording_session(
    body: RecordingSessionCreate,
    db: Session = Depends(get_db),
):
    project = db.query(Project).filter(Project.id == body.project_id).first()
    if not project:
        raise HTTPException(404, "Project not found")

    session = RecordingSession(
        project_id=body.project_id,
        name=body.name or f"Session {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        speaker_count=body.speaker_count,
        session_type=body.session_type,
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


@router.get("/recording-sessions/{session_id}", response_model=RecordingSessionResponse)
def get_recording_session(session_id: str, db: Session = Depends(get_db)):
    session = db.query(RecordingSession).filter(
        RecordingSession.id == session_id
    ).first()
    if not session:
        raise HTTPException(404, "Recording session not found")
    return session


@router.get("/projects/{project_id}/recording-sessions", response_model=List[RecordingSessionResponse])
def list_recording_sessions(project_id: str, db: Session = Depends(get_db)):
    return (
        db.query(RecordingSession)
        .filter(RecordingSession.project_id == project_id)
        .order_by(RecordingSession.created_at.desc())
        .all()
    )


@router.post("/recording-sessions/{session_id}/videos", response_model=VideoResponse)
async def upload_session_video(
    session_id: str,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    camera_role: str = Form(...),
    speaker_label: Optional[str] = Form(None),
    db: Session = Depends(get_db),
):
    session = db.query(RecordingSession).filter(
        RecordingSession.id == session_id
    ).first()
    if not session:
        raise HTTPException(404, "Recording session not found")

    project = session.project
    brand = project.brand

    source_folder = file_manager.get_source_folder(brand.name, project.name)
    dest = source_folder / file.filename
    await file_manager.save_uploaded_file(file, dest)

    video = SourceVideo(
        project_id=session.project_id,
        filename=file.filename,
        file_path=str(dest),
        status="uploaded",
        session_id=session_id,
        camera_role=camera_role,
        speaker_label=speaker_label,
    )
    db.add(video)
    db.commit()
    db.refresh(video)

    # Auto-start workflow
    engine = WorkflowEngine(db)
    workflow = engine.create_workflow(video.id)
    start_workflow_background(background_tasks, video.id, workflow.id)

    return video


@router.post("/recording-sessions/{session_id}/start")
def start_session_processing(
    session_id: str,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    session = db.query(RecordingSession).filter(
        RecordingSession.id == session_id
    ).first()
    if not session:
        raise HTTPException(404, "Recording session not found")

    if not session.source_videos:
        raise HTTPException(400, "Session has no uploaded videos")

    # Validate all source videos have workflows at REVIEW_OUTPUT or COMPLETE
    for video in session.source_videos:
        workflow = db.query(Workflow).filter(
            Workflow.source_video_id == video.id
        ).first()
        if not workflow:
            raise HTTPException(
                400,
                f"Video '{video.filename}' has no workflow yet",
            )
        if workflow.current_stage not in ("review_output", "complete"):
            raise HTTPException(
                400,
                f"Video '{video.filename}' workflow is at stage '{workflow.current_stage}', "
                f"must be at REVIEW_OUTPUT or COMPLETE before session processing can start",
            )

    session.status = "processing"
    db.commit()

    start_session_coordinator_background(background_tasks, session_id)
    return {"message": "Session processing started"}


@router.get("/recording-sessions/{session_id}/clips")
def get_session_clips(session_id: str, db: Session = Depends(get_db)):
    session = db.query(RecordingSession).filter(
        RecordingSession.id == session_id
    ).first()
    if not session:
        raise HTTPException(404, "Recording session not found")

    # Query clips via SourceVideo join
    clips = (
        db.query(Clip)
        .join(SourceVideo, Clip.source_video_id == SourceVideo.id)
        .filter(SourceVideo.session_id == session_id)
        .order_by(Clip.start_time)
        .all()
    )

    grouped = {}
    for clip in clips:
        if clip.speaker_index is not None:
            key = f"speaker_{clip.speaker_index}"
        else:
            key = "unassigned"
        grouped.setdefault(key, [])
        grouped[key].append({
            "id": clip.id,
            "source_video_id": clip.source_video_id,
            "start_time": clip.start_time,
            "end_time": clip.end_time,
            "duration": clip.duration,
            "status": clip.status,
            "speaker_index": clip.speaker_index,
            "suggested_hook": clip.suggested_hook,
            "suggested_caption": clip.suggested_caption,
        })

    return grouped


@router.post("/recording-sessions/{session_id}/export")
def export_session(session_id: str, db: Session = Depends(get_db)):
    session = db.query(RecordingSession).filter(
        RecordingSession.id == session_id
    ).first()
    if not session:
        raise HTTPException(404, "Recording session not found")

    if not session.source_videos:
        raise HTTPException(400, "Session has no source videos to export")

    project = session.project
    brand = project.brand

    exports_folder = file_manager.get_exports_folder(brand.name, project.name)
    os.makedirs(exports_folder, exist_ok=True)
    output_path = str(exports_folder / f"session_{session_id}.fcpxml")

    from backend.services.export.timeline_builder import TimelineBuilder
    builder = TimelineBuilder(db)
    builder.generate_session_fcpxml(session_id, output_path)

    # Find a source_video_id for the export record (use the first one)
    source_video_id = session.source_videos[0].id if session.source_videos else None
    if source_video_id:
        export_record = Export(
            source_video_id=source_video_id,
            export_type="session_fcpxml",
            output_path=output_path,
            fcpxml_path=output_path,
            status="completed",
        )
        db.add(export_record)
        db.commit()

    return FileResponse(
        output_path,
        media_type="application/xml",
        filename=f"session_{session_id}.fcpxml",
    )
