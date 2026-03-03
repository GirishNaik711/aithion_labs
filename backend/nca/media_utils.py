import json
import logging
from backend.nca.ffmpeg_wrapper import FFmpegWrapper

logger = logging.getLogger(__name__)

_wrapper = FFmpegWrapper()


async def get_media_metadata(file_path: str) -> dict:
    output = await _wrapper.run_ffprobe([
        "-v", "quiet",
        "-print_format", "json",
        "-show_format",
        "-show_streams",
        file_path
    ])

    data = json.loads(output)
    result = {
        "width": None,
        "height": None,
        "duration": None,
        "fps": None,
        "codec": None,
        "file_size": None,
        "aspect_ratio": None,
    }

    # Extract from format
    fmt = data.get("format", {})
    result["duration"] = float(fmt.get("duration", 0))
    result["file_size"] = int(fmt.get("size", 0))

    # Extract from video stream
    for stream in data.get("streams", []):
        if stream.get("codec_type") == "video":
            result["width"] = stream.get("width")
            result["height"] = stream.get("height")
            result["codec"] = stream.get("codec_name")

            # Parse fps from r_frame_rate (e.g. "30/1")
            r_frame_rate = stream.get("r_frame_rate", "0/1")
            try:
                num, den = r_frame_rate.split("/")
                result["fps"] = round(float(num) / float(den), 2)
            except (ValueError, ZeroDivisionError):
                result["fps"] = None

            # Calculate aspect ratio
            if result["width"] and result["height"]:
                from math import gcd
                g = gcd(result["width"], result["height"])
                w = result["width"] // g
                h = result["height"] // g
                result["aspect_ratio"] = f"{w}:{h}"

            break

    return result