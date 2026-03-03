import logging
from backend.nca.ffmpeg_wrapper import FFmpegWrapper

logger = logging.getLogger(__name__)


class AudioOperations:
    def __init__(self):
        self.ffmpeg = FFmpegWrapper()

    async def convert_to_wav(self, input_path: str, output_path: str) -> str:
        await self.ffmpeg.run_command([
            "-i", input_path,
            "-acodec", "pcm_s16le",
            "-ar", "16000",
            "-ac", "1",
            "-y", output_path
        ])
        logger.info(f"Converted to WAV -> {output_path}")
        return output_path

    async def convert_to_mp3(self, input_path: str, output_path: str, bitrate: str = "192k") -> str:
        await self.ffmpeg.run_command([
            "-i", input_path,
            "-codec:a", "libmp3lame",
            "-b:a", bitrate,
            "-y", output_path
        ])
        logger.info(f"Converted to MP3 -> {output_path}")
        return output_path