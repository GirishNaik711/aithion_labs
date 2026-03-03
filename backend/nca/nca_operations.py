import os
import logging
import httpx
from typing import List, Optional
from backend.nca.nca_client import NCAClient
from backend.nca.url_helper import local_path_to_url
from backend.nca.ffmpeg_wrapper import FFmpegWrapper
from backend.nca.video_operations import VideoOperations

logger = logging.getLogger(__name__)

_client = NCAClient()
_ffmpeg = FFmpegWrapper()
_video_ops = VideoOperations()


async def _download_result(url: str, output_path: str) -> str:
    """Download a file from NCA result URL to local path."""
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    async with httpx.AsyncClient(timeout=300.0) as client:
        res = await client.get(url)
        res.raise_for_status()
        with open(output_path, "wb") as f:
            f.write(res.content)
    logger.info(f"Downloaded: {url} -> {output_path}")
    return output_path


def _extract_url(nca_response: dict) -> str:
    """Extract the output URL from NCA response."""
    resp = nca_response.get("response", "")
    if isinstance(resp, str):
        return resp
    if isinstance(resp, dict):
        return resp.get("file_url", resp.get("url", ""))
    if isinstance(resp, list) and resp:
        item = resp[0]
        if isinstance(item, str):
            return item
        return item.get("file_url", item.get("url", ""))
    return ""


def _seconds_to_timecode(seconds: float) -> str:
    """Convert seconds to hh:mm:ss format for NCA trim endpoint."""
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


# ================================================================
# NCA Endpoints (no cloud storage needed)
# ================================================================

async def nca_get_metadata(file_path: str) -> dict:
    """Get video metadata via NCA /v1/media/metadata."""
    url = local_path_to_url(file_path)
    result = await _client.get_metadata(url)
    resp = result.get("response", {})

    if isinstance(resp, dict):
        return {
            "width": resp.get("width"),
            "height": resp.get("height"),
            "duration": resp.get("duration"),
            "fps": resp.get("fps"),
            "codec": resp.get("video_codec"),
            "file_size": resp.get("filesize"),
            "aspect_ratio": _calc_aspect(resp.get("width"), resp.get("height")),
        }
    return {}


# ================================================================
# Local FFmpeg Operations (NCA ffmpeg/compose, trim, caption
# all require cloud storage which we don't have locally)
# ================================================================

async def nca_cut_segment(file_path: str, output_path: str, start: float, end: float) -> str:
    """Cut a segment from video. Uses local FFmpeg."""
    logger.info(f"Cutting segment: {start:.1f}s - {end:.1f}s")
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    duration = end - start
    await _ffmpeg.run_command([
        "-i", file_path,
        "-ss", str(start),
        "-t", str(duration),
        "-c", "copy",
        "-y", output_path,
    ])
    return output_path


async def nca_crop_and_scale(
    file_path: str,
    output_path: str,
    crop_x: int, crop_y: int, crop_w: int, crop_h: int,
    output_w: int, output_h: int,
    start: float = None,
    duration: float = None,
) -> str:
    """Crop and scale video. Uses local FFmpeg."""
    logger.info(f"Crop: {crop_w}x{crop_h}+{crop_x}+{crop_y} -> Scale: {output_w}x{output_h}")
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    cmd = []
    if start is not None:
        cmd += ["-ss", str(start)]
    cmd += ["-i", file_path]
    if duration is not None:
        cmd += ["-t", str(duration)]
    vf = f"crop={crop_w}:{crop_h}:{crop_x}:{crop_y},scale={output_w}:{output_h}"
    cmd += [
        "-vf", vf,
        "-c:v", "libx264",
        "-crf", "23",
        "-preset", "fast",
        "-c:a", "aac",
        "-b:a", "128k",
        "-y", output_path,
    ]
    await _ffmpeg.run_command(cmd)
    return output_path


async def nca_extract_thumbnail(file_path: str, output_path: str, timestamp: float) -> str:
    """Extract a single frame as image. Uses local FFmpeg."""
    logger.info(f"Extracting thumbnail at {timestamp:.1f}s")
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    await _ffmpeg.run_command([
        "-i", file_path,
        "-ss", str(timestamp),
        "-vframes", "1",
        "-y", output_path,
    ])
    return output_path


async def nca_caption_video(
    video_path: str,
    srt_path: str,
    output_path: str,
    font: str = "Arial",
    font_size: int = 48,
    font_color: str = "#FFFFFF",
    background_color: str = "#000000",
    position: str = "bottom",
) -> str:
    """Burn SRT captions onto video. Uses local FFmpeg subtitles filter."""
    logger.info(f"Adding captions: {srt_path}")
    os.makedirs(os.path.dirname(output_path), exist_ok=True)

    # Escape path for FFmpeg subtitles filter (Windows backslashes and colons)
    escaped_srt = srt_path.replace("\\", "/").replace(":", "\\:")

    # Map position to ASS alignment + margin
    margin_v = 30
    alignment = 2  # bottom center
    if position in ("top", "top_center"):
        alignment = 8
        margin_v = 30
    elif position in ("center", "middle_center"):
        alignment = 5
        margin_v = 0

    # Remove # from hex colors for ASS format, convert to BGR
    fc = font_color.lstrip("#")
    bc = background_color.lstrip("#")
    # ASS uses &HBBGGRR& format
    ass_color = f"&H{fc[4:6]}{fc[2:4]}{fc[0:2]}&" if len(fc) == 6 else "&HFFFFFF&"
    ass_outline = f"&H{bc[4:6]}{bc[2:4]}{bc[0:2]}&" if len(bc) == 6 else "&H000000&"

    force_style = (
        f"FontName={font},"
        f"FontSize={font_size},"
        f"PrimaryColour={ass_color},"
        f"OutlineColour={ass_outline},"
        f"Alignment={alignment},"
        f"MarginV={margin_v},"
        f"Outline=2,"
        f"Shadow=1"
    )

    vf = f"subtitles='{escaped_srt}':force_style='{force_style}'"

    await _ffmpeg.run_command([
        "-i", video_path,
        "-vf", vf,
        "-c:v", "libx264",
        "-crf", "23",
        "-preset", "fast",
        "-c:a", "aac",
        "-b:a", "128k",
        "-y", output_path,
    ])
    return output_path


async def nca_extract_frames_batch(
    input_path: str,
    output_dir: str,
    output_pattern: str = "frame_%04d.jpg",
    fps_fraction: str = "1/2",
    scale_width: int = 640,
) -> list:
    """
    Extract multiple frames in a single FFmpeg pass (NCA-aware entry point).

    NCA batch frame extraction was never fully integrated, so this delegates
    directly to VideoOperations.extract_frames_batch() via local FFmpeg.
    Returns a sorted list of extracted file paths.
    """
    from backend.nca.video_operations import VideoOperations
    return await VideoOperations().extract_frames_batch(
        input_path, output_dir, output_pattern, fps_fraction, scale_width
    )


async def nca_extract_audio_chunk(file_path: str, output_path: str, start: float, duration: float) -> str:
    """Extract audio chunk as WAV. Uses local FFmpeg."""
    logger.info(f"Extracting audio: {start:.1f}s, duration: {duration:.1f}s")
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    await _ffmpeg.run_command([
        "-i", file_path,
        "-ss", str(start),
        "-t", str(duration),
        "-vn",
        "-acodec", "pcm_s16le",
        "-ar", "16000",
        "-ac", "1",
        "-y", output_path,
    ])
    return output_path


async def nca_concatenate(file_paths: list, output_path: str) -> str:
    """Concatenate multiple videos. Uses local FFmpeg."""
    logger.info(f"Concatenating {len(file_paths)} files")
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    await _video_ops.concatenate_videos(file_paths, output_path)
    return output_path


# ---- Helpers ----

def _calc_aspect(width, height) -> Optional[str]:
    if not width or not height:
        return None
    from math import gcd
    g = gcd(int(width), int(height))
    return f"{int(width)//g}:{int(height)//g}"