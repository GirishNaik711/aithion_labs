from backend.nca.media_utils import get_media_metadata


async def extract_video_metadata(file_path: str) -> dict:
    return await get_media_metadata(file_path)