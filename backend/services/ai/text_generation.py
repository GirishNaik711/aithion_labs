#backend/services/ai/text_generation.py
import json
import logging
from typing import List, Optional
from openai import AsyncOpenAI
from backend.config import settings
from backend.services.ai.base import TextGenerationService, TextGenerationResult

logger = logging.getLogger(__name__)


def _strip_code_fence(text: str) -> str:
    """Remove markdown code fences (```json ... ``` or ``` ... ```) from LLM output."""
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1]  # drop first line (```json or ```)
        text = text.rsplit("```", 1)[0]  # drop trailing ```
    return text.strip()


class OpenAITextGenerationService(TextGenerationService):
    def __init__(self, model: str = "gpt-4o"):
        self.client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
        self.model = model

    async def generate(self, prompt: str, system_prompt: Optional[str] = None) -> TextGenerationResult:
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        response = await self.client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=0.7,
        )

        choice = response.choices[0].message.content
        usage = response.usage

        return TextGenerationResult(
            text=choice,
            tokens_input=usage.prompt_tokens if usage else 0,
            tokens_output=usage.completion_tokens if usage else 0,
        )

    async def generate_hooks(self, transcript: str, clip_text: str, tone: str) -> List[str]:
        system_prompt = (
            "You are an expert social media content strategist. "
            "Generate engaging hooks for short-form video clips."
        )
        prompt = (
            f"Given this transcript excerpt from a video clip:\n\n"
            f'"{clip_text}"\n\n'
            f"Tone: {tone}\n\n"
            f"Generate 3 compelling hooks (opening lines) that would grab attention "
            f"on social media. Return as a JSON array of strings. Only return the JSON array, nothing else."
        )

        result = await self.generate(prompt, system_prompt)
        text = _strip_code_fence(result.text)
        try:
            hooks = json.loads(text)
            if isinstance(hooks, list):
                return hooks
        except json.JSONDecodeError:
            logger.warning("Failed to parse hooks JSON, returning raw text")
        return [text]

    async def generate_captions(self, transcript: str, style: str) -> str:
        system_prompt = (
            "You are an expert at writing social media captions and descriptions."
        )
        prompt = (
            f"Based on this transcript:\n\n"
            f'"{transcript}"\n\n'
            f"Style: {style}\n\n"
            f"Write a compelling social media caption with relevant hashtags. "
            f"Keep it concise and engaging."
        )

        result = await self.generate(prompt, system_prompt)
        return result.text

    async def recommend_clips(self, transcript: str, duration_min: int, duration_max: int) -> List[dict]:
        system_prompt = (
            "You are an expert video editor who identifies the most engaging segments "
            "from long-form content for short-form clips."
        )
        prompt = (
            f"Analyze this transcript and identify the best segments for short-form clips.\n\n"
            f"Transcript:\n{transcript}\n\n"
            f"Constraints:\n"
            f"- Each clip should be {duration_min}-{duration_max} seconds long\n"
            f"- Look for complete thoughts, strong statements, questions, or emotional moments\n"
            f"- Identify natural start and end points\n\n"
            f"Return a JSON array of objects with these fields:\n"
            f'- "start_time": float (seconds)\n'
            f'- "end_time": float (seconds)\n'
            f'- "reason": string (why this segment is engaging)\n'
            f'- "suggested_hook": string (attention-grabbing opener)\n\n'
            f"Only return the JSON array, nothing else."
        )

        result = await self.generate(prompt, system_prompt)
        text = _strip_code_fence(result.text)
        try:
            clips = json.loads(text)
            if isinstance(clips, list):
                return clips
        except json.JSONDecodeError:
            logger.warning("Failed to parse clip recommendations JSON")
        return []

    async def close(self):
        await self.client.close()

    def estimate_cost(self, tokens_input: int, tokens_output: int) -> float:
        # GPT-4o: $2.50/1M input, $10.00/1M output
        input_cost = (tokens_input / 1_000_000) * 2.50
        output_cost = (tokens_output / 1_000_000) * 10.00
        return round(input_cost + output_cost, 6)