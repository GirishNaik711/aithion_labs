from backend.config import settings
from backend.services.ai.base import (
    TranscriptionService, TextGenerationService, VisionService
)
from backend.services.ai.transcription import OpenAITranscriptionService
from backend.services.ai.text_generation import OpenAITextGenerationService
from backend.services.ai.vision import OpenAIVisionService
from backend.services.ai.vision_local import ONNXFaceDetectionService


def get_transcription_service(provider: str = None) -> TranscriptionService:
    provider = provider or settings.AI_TRANSCRIPTION_PROVIDER
    if provider == "openai":
        return OpenAITranscriptionService()
    # Future: elif provider == "local": return WhisperCppService()
    raise ValueError(f"Unknown transcription provider: {provider}")


def get_text_generation_service(provider: str = None) -> TextGenerationService:
    provider = provider or settings.AI_TEXT_PROVIDER
    if provider == "openai":
        return OpenAITextGenerationService()
    # Future: elif provider == "local": return OllamaService()
    raise ValueError(f"Unknown text generation provider: {provider}")


def get_vision_service(provider: str = None) -> VisionService:
    provider = provider or settings.AI_VISION_PROVIDER
    if provider == "openai":
        return OpenAIVisionService()
    elif provider == "onnx":
        return  ONNXFaceDetectionService()
    # Future: elif provider == "local": return MediaPipeService()
    raise ValueError(f"Unknown vision provider: {provider}")