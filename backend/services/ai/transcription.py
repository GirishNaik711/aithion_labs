import json
import logging
from openai import AsyncOpenAI
from backend.config import settings
from backend.services.ai.base import (
    TranscriptionService, TranscriptResult, TranscriptSegment
)
from dotenv import load_dotenv
load_dotenv()

logger = logging.getLogger(__name__)


def _segments_to_srt(segments: list) -> str:
    srt_lines = []
    for i, seg in enumerate(segments, 1):
        start = _seconds_to_srt_time(seg.start)
        end = _seconds_to_srt_time(seg.end)
        srt_lines.append(f"{i}")
        srt_lines.append(f"{start} --> {end}")
        srt_lines.append(seg.text.strip())
        srt_lines.append("")
    return "\n".join(srt_lines)


def _seconds_to_srt_time(seconds: float) -> str:
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int((seconds % 1) * 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


class OpenAITranscriptionService(TranscriptionService):
    def __init__(self):
        self.client = AsyncOpenAI()

    async def transcribe(self, audio_path: str) -> TranscriptResult:
        logger.info(f"Transcribing: {audio_path}")

        with open(audio_path, "rb") as audio_file:
            response = await self.client.audio.transcriptions.create(
                model="whisper-1",
                file=audio_file,
                response_format="verbose_json",
                timestamp_granularities=["segment"]
            )

        segments = []
        for seg in (response.segments or []):
            segments.append(TranscriptSegment(
                start=seg.get("start", seg.start) if isinstance(seg, dict) else seg.start,
                end=seg.get("end", seg.end) if isinstance(seg, dict) else seg.end,
                text=seg.get("text", seg.text) if isinstance(seg, dict) else seg.text,
            ))

        srt_content = _segments_to_srt(segments)

        return TranscriptResult(
            text=response.text,
            language=response.language or "en",
            segments=segments,
            srt_content=srt_content,
        )

    async def close(self):
        await self.client.close()

    def estimate_cost(self, duration_seconds: float) -> float:
        # Whisper: $0.006 per minute
        minutes = duration_seconds / 60.0
        return round(minutes * 0.006, 6)