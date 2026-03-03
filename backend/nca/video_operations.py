import glob
import logging
import os
from typing import List
from backend.nca.ffmpeg_wrapper import FFmpegWrapper

logger = logging.getLogger(__name__)


class VideoOperations:
    def __init__(self):
        self.ffmpeg = FFmpegWrapper()

    async def cut_segment(self, input_path: str, output_path: str, start: float, end: float) -> str:
        duration = end - start
        await self.ffmpeg.run_command([
            "-i", input_path,
            "-ss", str(start),
            "-t", str(duration),
            "-c", "copy",
            "-avoid_negative_ts", "make_zero",
            "-y", output_path
        ])
        logger.info(f"Cut segment: {start}s-{end}s -> {output_path}")
        return output_path

    async def crop_and_scale(
        self,
        input_path: str,
        output_path: str,
        crop_x: int,
        crop_y: int,
        crop_w: int,
        crop_h: int,
        output_w: int,
        output_h: int,
        start: float = None,
        duration: float = None,
    ) -> str:
        cmd = []
        if start is not None:
            cmd += ["-ss", str(start)]
        cmd += ["-i", input_path]
        if duration is not None:
            cmd += ["-t", str(duration)]
        vf = f"crop={crop_w}:{crop_h}:{crop_x}:{crop_y},scale={output_w}:{output_h}"
        cmd += ["-vf", vf, "-c:a", "copy", "-y", output_path]
        await self.ffmpeg.run_command(cmd)
        logger.info(f"Crop+scale -> {output_path}")
        return output_path

    async def crop_pad_and_scale(
        self,
        input_path: str,
        output_path: str,
        crop_x: int,
        crop_y: int,
        crop_w: int,
        crop_h: int,
        scale_w: int,
        scale_h: int,
        pad_top: int,
        pad_bottom: int,
        pad_left: int,
        pad_right: int,
        output_w: int,
        output_h: int,
        start: float = None,
        duration: float = None,
    ) -> str:
        """Crop a region, scale it, then pad to final output dimensions."""
        cmd = []
        if start is not None:
            cmd += ["-ss", str(start)]
        cmd += ["-i", input_path]
        if duration is not None:
            cmd += ["-t", str(duration)]

        # FFmpeg filter: crop → scale → pad
        # pad=width:height:x_offset:y_offset:color
        vf = (
            f"crop={crop_w}:{crop_h}:{crop_x}:{crop_y},"
            f"scale={scale_w}:{scale_h},"
            f"pad={output_w}:{output_h}:{pad_left}:{pad_top}:black"
        )
        cmd += ["-vf", vf, "-c:a", "copy", "-y", output_path]
        await self.ffmpeg.run_command(cmd)
        logger.info(f"Crop+pad+scale -> {output_path}")
        return output_path

    async def extract_frame(self, input_path: str, output_path: str, timestamp: float) -> str:
        await self.ffmpeg.run_command([
            "-i", input_path,
            "-ss", str(timestamp),
            "-frames:v", "1",
            "-q:v", "2",
            "-y", output_path
        ])
        logger.info(f"Extracted frame at {timestamp}s -> {output_path}")
        return output_path

    async def concatenate_videos(self, input_paths: List[str], output_path: str) -> str:
        # Create concat file
        concat_file = output_path + ".concat.txt"
        with open(concat_file, "w") as f:
            for p in input_paths:
                f.write(f"file '{p}'\n")

        await self.ffmpeg.run_command([
            "-f", "concat",
            "-safe", "0",
            "-i", concat_file,
            "-c", "copy",
            "-y", output_path
        ])

        # Cleanup concat file
        import os
        os.remove(concat_file)

        logger.info(f"Concatenated {len(input_paths)} videos -> {output_path}")
        return output_path

    async def extract_frames_batch(
        self,
        input_path: str,
        output_dir: str,
        output_pattern: str = "frame_%04d.jpg",
        fps_fraction: str = "1/2",
        scale_width: int = 640,
    ) -> list:
        """
        Extract multiple frames in a single FFmpeg pass using the fps filter.

        The fps filter emits one frame every (1/fps_fraction) seconds starting
        at t=0, so frame_0001.jpg corresponds to t=0, frame_0002.jpg to t=N, etc.
        scale_width controls the output width; height is set to -2 (auto, divisible
        by 2) so the ONNX model receives a smaller image and resizes internally.

        Returns a sorted list of absolute paths for every extracted file.
        """
        os.makedirs(output_dir, exist_ok=True)
        output_template = os.path.join(output_dir, output_pattern)
        vf = f"fps={fps_fraction},scale={scale_width}:-2"
        await self.ffmpeg.run_command([
            "-i", input_path,
            "-vf", vf,
            "-q:v", "2",
            "-y", output_template,
        ])
        # Derive the glob prefix from the pattern (everything before the first %)
        prefix = output_pattern.split("%")[0]
        suffix = output_pattern.rsplit(".", 1)[-1]
        extracted = sorted(
            glob.glob(os.path.join(output_dir, f"{prefix}*.{suffix}"))
        )
        logger.info(
            "extract_frames_batch: %d frames extracted -> %s",
            len(extracted), output_dir,
        )
        return extracted

    async def extract_audio(self, input_path: str, output_path: str) -> str:
        await self.ffmpeg.run_command([
            "-i", input_path,
            "-vn",
            "-acodec", "pcm_s16le",
            "-ar", "16000",
            "-ac", "1",
            "-y", output_path
        ])
        logger.info(f"Extracted audio -> {output_path}")
        return output_path