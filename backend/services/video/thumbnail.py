import logging
from typing import List
from backend.nca.video_operations import VideoOperations

logger = logging.getLogger(__name__)


class ThumbnailExtractor:
    def __init__(self):
        self.video_ops = VideoOperations()

    async def extract_thumbnail(self, video_path: str, output_path: str, timestamp: float) -> str:
        return await self.video_ops.extract_frame(video_path, output_path, timestamp)

    async def extract_thumbnails_batch(
        self,
        video_path: str,
        timestamps: List[float],
        output_dir: str,
    ) -> List[str]:
        import os
        os.makedirs(output_dir, exist_ok=True)
        paths = []
        for i, ts in enumerate(timestamps):
            out = os.path.join(output_dir, f"thumb_{i:03d}_{ts:.1f}s.jpg")
            await self.video_ops.extract_frame(video_path, out, ts)
            paths.append(out)
        return paths