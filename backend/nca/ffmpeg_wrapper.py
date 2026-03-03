import subprocess
import logging
import os
import sys

logger = logging.getLogger(__name__)

# On Windows, child processes inherit the parent's process group and receive
# SIGINT when uvicorn's StatReloader restarts the server. Isolating FFmpeg in
# its own process group prevents it from being killed by those signals.
_SUBPROCESS_FLAGS: dict = {}
if sys.platform == "win32":
    _SUBPROCESS_FLAGS["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP


class FFmpegWrapper:
    """FFmpeg wrapper using subprocess (cross-platform, works on Windows)."""

    async def run_command(self, args: list, ffmpeg_path: str = "ffmpeg") -> str:
        cmd = [ffmpeg_path] + args
        logger.info(f"FFmpeg: {' '.join(cmd)}")

        result = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            **_SUBPROCESS_FLAGS,
        )

        if result.returncode != 0:
            stderr = result.stderr.decode("utf-8", errors="replace")
            logger.error(f"FFmpeg failed:\n{stderr[-1000:]}")
            raise RuntimeError(f"FFmpeg failed (exit {result.returncode}): {stderr[-500:]}")

        return result.stdout.decode("utf-8", errors="replace")

    async def run_ffprobe(self, args: list, ffprobe_path: str = "ffprobe") -> str:
        cmd = [ffprobe_path] + args
        logger.info(f"FFprobe: {' '.join(cmd)}")

        result = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            **_SUBPROCESS_FLAGS,
        )

        if result.returncode != 0:
            stderr = result.stderr.decode("utf-8", errors="replace")
            logger.error(f"FFprobe failed:\n{stderr[-1000:]}")
            raise RuntimeError(f"FFprobe failed (exit {result.returncode}): {stderr[-500:]}")

        return result.stdout.decode("utf-8", errors="replace")