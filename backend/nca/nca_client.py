import logging
import httpx
from typing import Optional, List
from backend.config import settings

logger = logging.getLogger(__name__)

TIMEOUT = httpx.Timeout(600.0, connect=30.0)


class NCAClient:
    """HTTP client for NCA Toolkit API."""

    def __init__(self):
        self.base_url = settings.NCA_BASE_URL.rstrip("/")
        self.api_key = settings.NCA_API_KEY or ""
        self.headers = {
            "x-api-key": self.api_key,
            "Content-Type": "application/json",
        }

    async def _post(self, endpoint: str, payload: dict) -> dict:
        url = f"{self.base_url}{endpoint}"
        logger.info(f"NCA Request: POST {url}")
        logger.info(f"NCA Payload: {payload}")
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            res = await client.post(url, json=payload, headers=self.headers)
            logger.info(f"NCA Response [{res.status_code}]: {res.text[:1000]}")
            res.raise_for_status()
            return res.json()

    async def _get(self, endpoint: str) -> dict:
        url = f"{self.base_url}{endpoint}"
        logger.info(f"NCA Request: GET {url}")
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            res = await client.get(url, headers=self.headers)
            logger.info(f"NCA Response [{res.status_code}]: {res.text[:1000]}")
            res.raise_for_status()
            return res.json()

    # ---- Toolkit ----

    async def test_connection(self) -> dict:
        """GET /v1/toolkit/test"""
        return await self._get("/v1/toolkit/test")

    # ---- Media ----

    async def get_metadata(self, media_url: str) -> dict:
        """POST /v1/media/metadata"""
        return await self._post("/v1/media/metadata", {
            "media_url": media_url,
        })

    # ---- Video ----

    async def trim_video(
        self,
        video_url: str,
        start: Optional[str] = None,
        end: Optional[str] = None,
    ) -> dict:
        """
        POST /v1/video/trim
        start/end must be strings in format "hh:mm:ss" or "mm:ss"
        """
        payload = {"video_url": video_url}
        if start:
            payload["start"] = start
        if end:
            payload["end"] = end
        return await self._post("/v1/video/trim", payload)

    async def extract_thumbnail(self, video_url: str, second: float = 0) -> dict:
        """POST /v1/video/thumbnail"""
        return await self._post("/v1/video/thumbnail", {
            "video_url": video_url,
            "second": second,
        })

    async def caption_video(
        self,
        video_url: str,
        captions: Optional[str] = None,
        settings: Optional[dict] = None,
    ) -> dict:
        """
        POST /v1/video/caption
        captions: raw text, SRT URL, ASS URL, or None for auto-transcribe
        settings: style options (line_color, word_color, font_family, font_size, position, style, etc.)
        """
        payload = {"video_url": video_url}
        if captions:
            payload["captions"] = captions
        if settings:
            payload["settings"] = settings
        return await self._post("/v1/video/caption", payload)

    # ---- FFmpeg Compose ----

    async def ffmpeg_compose(
        self,
        inputs: List[dict],
        outputs: List[dict],
        filters: Optional[List[dict]] = None,
        global_options: Optional[List[dict]] = None,
    ) -> dict:
        """
        POST /v1/ffmpeg/compose

        inputs: [{"file_url": "...", "options": [{"option": "-ss", "argument": 10}]}]
        filters: [{"filter": "crop=1080:1080:420:0,scale=1080:1080"}]
        outputs: [{"options": [{"option": "-c:v", "argument": "libx264"}]}]
        """
        payload = {
            "inputs": inputs,
            "outputs": outputs,
        }
        if filters:
            payload["filters"] = filters
        if global_options:
            payload["global_options"] = global_options
        return await self._post("/v1/ffmpeg/compose", payload)