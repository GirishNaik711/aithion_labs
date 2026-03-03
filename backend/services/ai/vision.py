import base64
import json
import logging
from typing import Optional
from openai import AsyncOpenAI
from backend.config import settings
from backend.services.ai.base import VisionService, FaceDetectionResult

logger = logging.getLogger(__name__)


class OpenAIVisionService(VisionService):
    def __init__(self, model: str = "gpt-4o"):
        self.client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
        self.model = model

    def _encode_image(self, image_path: str) -> str:
        with open(image_path, "rb") as f:
            return base64.b64encode(f.read()).decode("utf-8")

    async def detect_faces(self, image_path: str) -> FaceDetectionResult:
        b64 = self._encode_image(image_path)

        response = await self.client.chat.completions.create(
            model=self.model,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a computer vision assistant. Analyze images and return "
                        "face bounding box coordinates in JSON format."
                    ),
                },
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": (
                                "Detect all visible human faces in this image. "
                                "Return a JSON object with a 'faces' array. Each face should have: "
                                '"x" (center x), "y" (center y), "width", "height", "confidence" (0-1). '
                                "Coordinates should be in pixels relative to image dimensions. "
                                "Also include 'image_width' and 'image_height' in the response. "
                                "Only return JSON, nothing else."
                            ),
                        },
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:image/jpeg;base64,{b64}",
                                "detail": "high",
                            },
                        },
                    ],
                },
            ],
            max_tokens=1000,
        )

        text = response.choices[0].message.content or ""
        try:
            # GPT-4o sometimes wraps JSON in a markdown code fence.
            # Strip ``` ... ``` blocks before attempting to parse.
            stripped = text.strip()
            if stripped.startswith("```"):
                # Remove opening fence line (e.g. ```json or ```)
                first_newline = stripped.find("\n")
                if first_newline != -1:
                    stripped = stripped[first_newline + 1:]
                # Remove closing fence
                if stripped.endswith("```"):
                    stripped = stripped[: stripped.rfind("```")].rstrip()
            data = json.loads(stripped)
            faces = data.get("faces", [])
            primary_center = None
            if faces:
                f = faces[0]
                primary_center = (f.get("x", 0), f.get("y", 0))
            return FaceDetectionResult(faces=faces, primary_face_center=primary_center)
        except json.JSONDecodeError as exc:
            logger.warning(
                "Failed to parse face detection JSON: %s | raw response was: %r",
                exc,
                text[:500],
            )
            return FaceDetectionResult(faces=[], primary_face_center=None)

    async def analyze_frame(self, image_path: str, prompt: str) -> str:
        b64 = self._encode_image(image_path)

        response = await self.client.chat.completions.create(
            model=self.model,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:image/jpeg;base64,{b64}",
                                "detail": "high",
                            },
                        },
                    ],
                }
            ],
            max_tokens=1000,
        )

        return response.choices[0].message.content

    async def close(self):
        await self.client.close()

    def estimate_cost(self, tokens_input: int, tokens_output: int) -> float:
        input_cost = (tokens_input / 1_000_000) * 2.50
        output_cost = (tokens_output / 1_000_000) * 10.00
        return round(input_cost + output_cost, 6)