import uuid
from datetime import UTC, datetime
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, BackgroundTasks, Query
from sqlalchemy.orm import Session
from typing import List

from backend.database import get_db
from backend.models.project import Project
from backend.models.source_video import SourceVideo
from backend.models.clip import Clip
from backend.schemas.video import VideoResponse
from backend.schemas.clip import ClipResponse, ClipExportItem, StageDataExport, StageDataImport
from backend.services.storage.file_manager import FileManager
from backend.services.workflow.engine import WorkflowEngine
from backend.services.workflow.background import start_workflow_background

router = APIRouter(tags=["Videos"])
file_manager = FileManager()


@router.post("/api/projects/{project_id}/videos", response_model=VideoResponse)
async def upload_video(
    project_id: str,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    is_multi_speaker: bool = Query(False, description="Enable N-speaker mode for Zoom/multi-person videos"),
    db: Session = Depends(get_db),
):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(404, "Project not found")

    brand = project.brand
    source_folder = file_manager.get_source_folder(brand.name, project.name)

    dest = source_folder / file.filename
    await file_manager.save_uploaded_file(file, dest)

    video = SourceVideo(
        project_id=project_id,
        filename=file.filename,
        file_path=str(dest),
        status="uploaded",
        is_multi_speaker=1 if is_multi_speaker else 0,
    )
    db.add(video)
    db.commit()
    db.refresh(video)

    # Auto-start workflow
    engine = WorkflowEngine(db)
    workflow = engine.create_workflow(video.id)
    start_workflow_background(background_tasks, video.id, workflow.id)

    return video


@router.get("/api/projects/{project_id}/videos", response_model=List[VideoResponse])
def list_videos(project_id: str, db: Session = Depends(get_db)):
    return db.query(SourceVideo).filter(SourceVideo.project_id == project_id).all()


@router.get("/api/videos/{video_id}", response_model=VideoResponse)
def get_video(video_id: str, db: Session = Depends(get_db)):
    video = db.query(SourceVideo).filter(SourceVideo.id == video_id).first()
    if not video:
        raise HTTPException(404, "Video not found")
    return video


@router.delete("/api/videos/{video_id}")
def delete_video(video_id: str, db: Session = Depends(get_db)):
    video = db.query(SourceVideo).filter(SourceVideo.id == video_id).first()
    if not video:
        raise HTTPException(404, "Video not found")
    db.delete(video)
    db.commit()
    return {"detail": "Video deleted"}


@router.get("/api/videos/{video_id}/transcript")
def get_transcript(video_id: str, db: Session = Depends(get_db)):
    video = db.query(SourceVideo).filter(SourceVideo.id == video_id).first()
    if not video:
        raise HTTPException(404, "Video not found")
    return {
        "video_id": video.id,
        "text": video.transcript_text,
        "language": video.transcript_language,
        "srt_path": video.transcript_srt_path,
    }


@router.get("/api/videos/{video_id}/clips", response_model=List[ClipResponse])
def get_video_clips(video_id: str, db: Session = Depends(get_db)):
    return db.query(Clip).filter(Clip.source_video_id == video_id).order_by(Clip.start_time).all()


@router.get("/api/videos/{video_id}/export-stage-data")
def export_stage_data(video_id: str, db: Session = Depends(get_db)):
    video = db.query(SourceVideo).filter(SourceVideo.id == video_id).first()
    if not video:
        raise HTTPException(404, "Video not found")

    clips = db.query(Clip).filter(Clip.source_video_id == video_id).order_by(Clip.start_time).all()

    export_clips = [
        ClipExportItem(
            start_time=c.start_time,
            end_time=c.end_time,
            duration=c.duration,
            status=c.status,
            suggested_hook=c.suggested_hook,
            suggested_caption=c.suggested_caption,
            suggested_description=c.suggested_description,
            suggested_tags=c.suggested_tags,
            hook_edited=c.hook_edited,
            hook_approved=c.hook_approved or False,
            speakers_detected=c.speakers_detected,
            speaker_index=c.speaker_index,
        )
        for c in clips
    ]

    return StageDataExport(
        exported_at=datetime.now(UTC).isoformat(),
        video_id=video_id,
        video_filename=video.filename,
        clip_count=len(export_clips),
        clips=export_clips,
    )


@router.post("/api/videos/{video_id}/import-stage-data")
def import_stage_data(video_id: str, payload: StageDataImport, db: Session = Depends(get_db)):
    video = db.query(SourceVideo).filter(SourceVideo.id == video_id).first()
    if not video:
        raise HTTPException(404, "Video not found")

    imported = 0
    updated = 0
    created = 0
    TIME_TOLERANCE = 0.5

    if payload.match_strategy == "replace_all":
        db.query(Clip).filter(Clip.source_video_id == video_id).delete()
        db.flush()

        for item in payload.clips:
            clip = Clip(
                id=str(uuid.uuid4()),
                source_video_id=video_id,
                start_time=item.start_time,
                end_time=item.end_time,
                duration=item.duration or (item.end_time - item.start_time),
                status=item.status,
                suggested_hook=item.suggested_hook,
                suggested_caption=item.suggested_caption,
                suggested_description=item.suggested_description,
                suggested_tags=item.suggested_tags,
                hook_edited=item.hook_edited,
                hook_approved=item.hook_approved,
                speakers_detected=item.speakers_detected,
                speaker_index=item.speaker_index,
            )
            db.add(clip)
            created += 1
            imported += 1

    else:  # timestamp matching
        existing_clips = db.query(Clip).filter(Clip.source_video_id == video_id).all()

        for item in payload.clips:
            matched = None
            for ec in existing_clips:
                if (abs(ec.start_time - item.start_time) < TIME_TOLERANCE and
                        abs(ec.end_time - item.end_time) < TIME_TOLERANCE):
                    matched = ec
                    break

            if matched:
                matched.status = item.status
                matched.suggested_hook = item.suggested_hook
                matched.suggested_caption = item.suggested_caption
                matched.suggested_description = item.suggested_description
                matched.suggested_tags = item.suggested_tags
                matched.hook_edited = item.hook_edited
                matched.hook_approved = item.hook_approved
                if item.speakers_detected is not None:
                    matched.speakers_detected = item.speakers_detected
                if item.speaker_index is not None:
                    matched.speaker_index = item.speaker_index
                updated += 1
            else:
                clip = Clip(
                    id=str(uuid.uuid4()),
                    source_video_id=video_id,
                    start_time=item.start_time,
                    end_time=item.end_time,
                    duration=item.duration or (item.end_time - item.start_time),
                    status=item.status,
                    suggested_hook=item.suggested_hook,
                    suggested_caption=item.suggested_caption,
                    suggested_description=item.suggested_description,
                    suggested_tags=item.suggested_tags,
                    hook_edited=item.hook_edited,
                    hook_approved=item.hook_approved,
                    speakers_detected=item.speakers_detected,
                    speaker_index=item.speaker_index,
                )
                db.add(clip)
                created += 1

            imported += 1

    db.commit()
    return {
        "imported": imported,
        "updated": updated,
        "created": created,
        "total_in_payload": len(payload.clips),
    }