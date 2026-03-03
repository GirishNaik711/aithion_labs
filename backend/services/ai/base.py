from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class TranscriptSegment:
    start: float
    end: float
    text: str


@dataclass
class TranscriptResult:
    text: str
    language: str
    segments: List[TranscriptSegment]
    srt_content: str


@dataclass
class FaceDetectionResult:
    faces: List[dict]  # [{"x": 450, "y": 300, "width": 200, "height": 200, "confidence": 0.95}]
    primary_face_center: Optional[tuple] = None  # (x, y)
    speakers: List[dict] = field(default_factory=list)  # ALL N faces sorted left→right


@dataclass
class TextGenerationResult:
    text: str
    tokens_input: int = 0
    tokens_output: int = 0


class TranscriptionService(ABC):
    @abstractmethod
    async def transcribe(self, audio_path: str) -> TranscriptResult:
        pass

    async def close(self):
        pass


class TextGenerationService(ABC):
    @abstractmethod
    async def generate(self, prompt: str, system_prompt: Optional[str] = None) -> TextGenerationResult:
        pass

    @abstractmethod
    async def generate_hooks(self, transcript: str, clip_text: str, tone: str) -> List[str]:
        pass

    @abstractmethod
    async def generate_captions(self, transcript: str, style: str) -> str:
        pass

    @abstractmethod
    async def recommend_clips(self, transcript: str, duration_min: int, duration_max: int) -> List[dict]:
        pass

    async def close(self):
        pass


class VisionService(ABC):
    @abstractmethod
    async def detect_faces(self, image_path: str) -> FaceDetectionResult:
        pass

    @abstractmethod
    async def analyze_frame(self, image_path: str, prompt: str) -> str:
        pass

    async def close(self):
        pass