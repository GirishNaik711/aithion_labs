import logging
from dataclasses import dataclass
from backend.nca.ffmpeg_wrapper import FFmpegWrapper

logger = logging.getLogger(__name__)


@dataclass
class CaptionStyle:
    font: str = "Arial"
    color: str = "#FFFFFF"
    background_color: str = "#000000"
    size: int = 48
    position: str = "bottom"  # top, middle, bottom


class VideoCaptioner:
    def __init__(self):
        self.ffmpeg = FFmpegWrapper()

    def _position_to_margin(self, position: str, size: int) -> str:
        if position == "top":
            return f"MarginV={size}"
        elif position == "middle":
            return "Alignment=10"
        else:  # bottom
            return f"MarginV={size // 2}"

    async def add_captions(
        self,
        input_path: str,
        output_path: str,
        srt_path: str,
        style: CaptionStyle,
    ) -> str:
        # Build subtitles filter with styling
        force_style = (
            f"FontName={style.font},"
            f"FontSize={style.size},"
            f"PrimaryColour=&H00{style.color.lstrip('#')[4:6]}{style.color.lstrip('#')[2:4]}{style.color.lstrip('#')[0:2]},"
            f"BackColour=&H00000000,"
            f"BorderStyle=1,"
            f"Outline=2,"
            f"Shadow=0,"
            f"{self._position_to_margin(style.position, style.size)}"
        )

        # Escape special chars in path for ffmpeg filter
        escaped_srt = srt_path.replace("\\", "\\\\").replace(":", "\\:")

        vf = f"subtitles={escaped_srt}:force_style='{force_style}'"

        await self.ffmpeg.run_command([
            "-i", input_path,
            "-vf", vf,
            "-c:a", "copy",
            "-y", output_path
        ])
        logger.info(f"Added captions -> {output_path}")
        return output_path