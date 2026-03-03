from backend.nca.video_operations import VideoOperations

_ops = VideoOperations()


async def cut_clip(input_path: str, output_path: str, start: float, end: float) -> str:
    return await _ops.cut_segment(input_path, output_path, start, end)