import logging
from sqlalchemy.orm import Session

from backend.config import settings
from backend.models.source_video import SourceVideo
from backend.services.workflow.stages import WorkflowStage
from backend.services.workflow.task_runner import register_processor

logger = logging.getLogger(__name__)


@register_processor(WorkflowStage.INGEST)
async def process_ingest(source_video_id: str, workflow_id: str, db: Session):
    video = db.query(SourceVideo).filter(SourceVideo.id == source_video_id).first()
    if not video:
        raise ValueError(f"Source video {source_video_id} not found")

    logger.info(f"Ingesting video: {video.filename}")

    if settings.PROCESSING_BACKEND == "nca":
        from backend.nca.nca_operations import nca_get_metadata
        metadata = await nca_get_metadata(video.file_path)
    else:
        from backend.nca.media_utils import get_media_metadata
        metadata = await get_media_metadata(video.file_path)

    video.width = metadata.get("width")
    video.height = metadata.get("height")
    video.duration = metadata.get("duration")
    video.fps = metadata.get("fps")
    video.codec = metadata.get("codec")
    video.file_size = metadata.get("file_size")
    video.aspect_ratio = metadata.get("aspect_ratio")
    video.status = "ingested"

    db.commit()
    logger.info(f"Ingested: {video.width}x{video.height}, {video.duration:.1f}s, {video.codec}")