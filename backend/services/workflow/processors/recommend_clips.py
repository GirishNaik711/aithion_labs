import json
import logging
import os
from sqlalchemy.orm import Session

from backend.models.source_video import SourceVideo
from backend.models.clip import Clip
from backend.models.brand_preference import BrandPreference
from backend.services.workflow.stages import WorkflowStage
from backend.services.workflow.task_runner import register_processor
from backend.services.ai.provider_factory import get_text_generation_service
from backend.services.credits.monitor import CreditMonitor

logger = logging.getLogger(__name__)


@register_processor(WorkflowStage.RECOMMEND_CLIPS)
async def process_recommend_clips(source_video_id: str, workflow_id: str, db: Session):
    video = db.query(SourceVideo).filter(SourceVideo.id == source_video_id).first()
    if not video:
        raise ValueError(f"Source video {source_video_id} not found")

    if not video.transcript_text:
        raise ValueError("No transcript available for clip recommendation")

    logger.info(f"Recommending clips for: {video.filename}")

    # Get brand preferences for duration constraints
    project = video.project
    brand = project.brand if project else None
    prefs = None
    if brand:
        prefs = db.query(BrandPreference).filter(BrandPreference.brand_id == brand.id).first()

    min_duration = prefs.default_clip_duration_min if prefs and prefs.default_clip_duration_min else 15
    max_duration = prefs.default_clip_duration_max if prefs and prefs.default_clip_duration_max else 60
    video_duration = video.duration or 0

    service = get_text_generation_service()

    # Build prompt
    transcript_text = video.transcript_text[:8000]  # Limit to avoid token overflow

    prompt = f"""Analyze this video transcript and recommend 3-5 compelling clip segments for social media.

VIDEO DURATION: {video_duration:.0f} seconds
CLIP CONSTRAINTS: Each clip must be between {min_duration} and {max_duration} seconds long.

TRANSCRIPT:
{transcript_text}

Return a JSON array where each element has:
- "start_time": start time in seconds (number)
- "end_time": end time in seconds (number)
- "reason": why this segment is compelling (string)
- "suggested_hook": a short attention-grabbing hook for this clip (string)

IMPORTANT:
- Return ONLY the JSON array, no markdown, no code blocks, no other text.
- All times must be within 0 and {video_duration:.0f}.
- Each clip must be between {min_duration} and {max_duration} seconds.

Example format:
[{{"start_time": 30, "end_time": 75, "reason": "Key insight about topic", "suggested_hook": "You won't believe what happens next"}}]"""

    try:
        result = await service.generate(prompt, system_prompt="You are a video editor AI. Return only valid JSON arrays.")
        logger.info(f"AI response: {result.text[:500]}")

        # Parse response — strip markdown code blocks if present
        response_text = result.text.strip()
        if response_text.startswith("```"):
            # Remove ```json and ``` wrappers
            lines = response_text.split("\n")
            response_text = "\n".join(
                line for line in lines
                if not line.strip().startswith("```")
            )

        clips_data = json.loads(response_text)

        if not isinstance(clips_data, list):
            raise ValueError(f"Expected JSON array, got {type(clips_data)}")

        logger.info(f"Parsed {len(clips_data)} clip recommendations")

        # Load face data for speaker count (DETECT_FACES runs before this stage)
        metadata_dir = os.path.join(os.path.dirname(video.file_path), "..", "metadata")
        face_data_path = os.path.join(metadata_dir, f"{video.id}_faces.json")
        face_data = {}
        if os.path.exists(face_data_path):
            with open(face_data_path, "r") as fd:
                loaded = json.load(fd)
                if isinstance(loaded, dict):
                    face_data = loaded
        summary_speakers = face_data.get("summary", {}).get("speakers_count", 0)
        face_segments = face_data.get("segments", [])

        created_count = 0
        for clip_rec in clips_data:
            start = float(clip_rec.get("start_time", 0))
            end = float(clip_rec.get("end_time", 0))
            duration = end - start

            # Validate
            if start < 0 or end <= start or end > video_duration + 1:
                logger.warning(f"Skipping invalid clip: {start:.1f}-{end:.1f}")
                continue
            if duration < 5:  # Minimum sanity check
                logger.warning(f"Skipping too-short clip: {duration:.1f}s")
                continue

            clip = Clip(
                source_video_id=source_video_id,
                start_time=start,
                end_time=end,
                duration=duration,
                suggested_hook=clip_rec.get("suggested_hook", ""),
                status="pending",
            )
            clip.speakers_detected = _get_clip_speakers_count(face_segments, start, end) or max(summary_speakers, 1)
            db.add(clip)
            created_count += 1
            logger.info(f"Created clip: {start:.1f}s - {end:.1f}s ({duration:.1f}s)")

        db.commit()
        logger.info(f"Committed {created_count} clips to database")

        # Verify clips were saved
        saved = db.query(Clip).filter(Clip.source_video_id == source_video_id).count()
        logger.info(f"Verification: {saved} clips in database for video {source_video_id[:8]}...")

        # Log credit usage
        CreditMonitor(db).log_usage(
            provider="openai",
            service="text_generation",
            model="gpt-4o",
            tokens_input=result.tokens_input or 0,
            tokens_output=result.tokens_output or 0,
            estimated_cost=0.01,
            source_video_id=source_video_id,
        )

    except json.JSONDecodeError as e:
        logger.error(f"Failed to parse AI response as JSON: {e}")
        logger.error(f"Raw response: {result.text[:1000]}")
        raise ValueError(f"AI returned invalid JSON for clip recommendations: {e}")
    except Exception as e:
        logger.error(f"Clip recommendation failed: {e}", exc_info=True)
        raise
    finally:
        await service.close()


def _get_clip_speakers_count(segments: list, clip_start: float, clip_end: float) -> int:
    """Return the max speakers_count across segments overlapping the clip's time range."""
    max_count = 0
    for seg in segments:
        if seg.get("end_time", 0) <= clip_start or seg.get("start_time", 0) >= clip_end:
            continue
        count = seg.get("speakers_count", 0)
        if count > max_count:
            max_count = count
    return max_count