#backend/services/workflow/processors/generate_hooks.py
import logging
from sqlalchemy.orm import Session

from backend.models.source_video import SourceVideo
from backend.models.clip import Clip
from backend.services.workflow.stages import WorkflowStage
from backend.services.workflow.task_runner import register_processor
from backend.services.ai.provider_factory import get_text_generation_service
from backend.services.credits.monitor import CreditMonitor

logger = logging.getLogger(__name__)


@register_processor(WorkflowStage.GENERATE_HOOKS)
async def process_generate_hooks(source_video_id: str, workflow_id: str, db: Session):
    video = db.query(SourceVideo).filter(SourceVideo.id == source_video_id).first()
    if not video:
        raise ValueError(f"Source video {source_video_id} not found")

    # Only process approved clips
    clips = db.query(Clip).filter(
        Clip.source_video_id == source_video_id,
        Clip.status == "approved",
    ).all()

    if not clips:
        logger.warning("No approved clips found, skipping hook generation")
        return

    project = video.project
    brand = project.brand if project else None
    prefs = brand.preferences if brand else None
    tone = prefs.tone if prefs else "professional"

    service = get_text_generation_service()
    transcript = video.transcript_text or ""

    try:
        for clip in clips:
            # Extract clip portion of transcript (approximate by time)
            clip_text = _extract_clip_text(transcript, clip.start_time, clip.end_time, video.duration)

            try:
                hooks = await service.generate_hooks(transcript, clip_text, tone)
                clip.suggested_hook = hooks[0] if hooks else ""
            except Exception as e:
                logger.warning(f"Hook generation failed for clip {clip.id}: {e}")
                clip.suggested_hook = ""

        db.commit()

        monitor = CreditMonitor(db)
        monitor.log_usage(
            provider="openai",
            service="text_generation",
            model="gpt-4o",
            estimated_cost=0.005 * len(clips),
            source_video_id=source_video_id,
        )

        logger.info(f"Generated hooks for {len(clips)} clips")
    finally:
        await service.close()


def _extract_clip_text(full_text: str, start: float, end: float, total_duration: float) -> str:
    """Approximate extraction of text for a time range."""
    if not full_text or not total_duration:
        return full_text or ""

    chars = len(full_text)
    start_char = int((start / total_duration) * chars)
    end_char = int((end / total_duration) * chars)

    # Expand to word boundaries
    while start_char > 0 and full_text[start_char] != ' ':
        start_char -= 1
    while end_char < chars and full_text[end_char - 1] != ' ':
        end_char += 1

    return full_text[start_char:end_char].strip()