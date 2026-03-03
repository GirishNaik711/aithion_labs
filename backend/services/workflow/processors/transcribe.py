import os
import logging
from sqlalchemy.orm import Session

from backend.config import settings
from backend.models.source_video import SourceVideo
from backend.services.workflow.stages import WorkflowStage
from backend.services.workflow.task_runner import register_processor
from backend.services.ai.provider_factory import get_transcription_service
from backend.services.credits.monitor import CreditMonitor

logger = logging.getLogger(__name__)

MAX_CHUNK_DURATION = 600  # 10 min chunks for Whisper 25MB limit


@register_processor(WorkflowStage.TRANSCRIBE)
async def process_transcribe(source_video_id: str, workflow_id: str, db: Session):
    video = db.query(SourceVideo).filter(SourceVideo.id == source_video_id).first()
    if not video:
        raise ValueError(f"Source video {source_video_id} not found")

    logger.info(f"Transcribing: {video.filename}")

    audio_dir = os.path.dirname(video.file_path)
    duration = video.duration or 0

    service = get_transcription_service()
    all_text = []
    all_segments = []
    language = "en"
    total_cost = 0.0

    chunk_starts = list(range(0, max(int(duration), 1), MAX_CHUNK_DURATION))

    try:
        for i, start in enumerate(chunk_starts):
            chunk_dur = min(MAX_CHUNK_DURATION, duration - start)
            chunk_path = os.path.join(audio_dir, f"{video.id}_chunk_{i}.wav")

            # Extract audio chunk
            if settings.PROCESSING_BACKEND == "nca":
                from backend.nca.nca_operations import nca_extract_audio_chunk
                await nca_extract_audio_chunk(video.file_path, chunk_path, start, chunk_dur)
            else:
                from backend.nca.ffmpeg_wrapper import FFmpegWrapper
                ffmpeg = FFmpegWrapper()
                await ffmpeg.run_command([
                    "-i", video.file_path,
                    "-ss", str(start), "-t", str(chunk_dur),
                    "-vn", "-acodec", "pcm_s16le", "-ar", "16000", "-ac", "1",
                    "-y", chunk_path
                ])

            # Transcribe via OpenAI Whisper
            result = await service.transcribe(chunk_path)

            for seg in result.segments:
                seg.start += start
                seg.end += start
                all_segments.append(seg)

            all_text.append(result.text)
            language = result.language
            total_cost += service.estimate_cost(chunk_dur)

            try:
                os.remove(chunk_path)
            except OSError:
                pass
    finally:
        await service.close()

    full_text = " ".join(all_text)

    # Generate SRT
    srt_lines = []
    for i, seg in enumerate(all_segments, 1):
        srt_lines.append(str(i))
        srt_lines.append(f"{_srt_time(seg.start)} --> {_srt_time(seg.end)}")
        srt_lines.append(seg.text.strip())
        srt_lines.append("")

    srt_path = os.path.join(audio_dir, f"{video.id}_transcript.srt")
    with open(srt_path, "w", encoding="utf-8") as f:
        f.write("\n".join(srt_lines))

    video.transcript_text = full_text
    video.transcript_srt_path = srt_path
    video.transcript_language = language
    video.status = "transcribed"
    db.commit()

    CreditMonitor(db).log_usage(
        provider="openai", service="transcription", model="whisper-1",
        estimated_cost=total_cost, source_video_id=source_video_id,
    )
    logger.info(f"Transcription complete: {len(full_text)} chars, {len(chunk_starts)} chunks")


def _srt_time(seconds: float) -> str:
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int((seconds % 1) * 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"