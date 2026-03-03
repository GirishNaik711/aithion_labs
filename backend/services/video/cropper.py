from backend.nca.video_operations import VideoOperations

_ops = VideoOperations()


async def crop_and_scale(
    input_path: str,
    output_path: str,
    crop_x: int,
    crop_y: int,
    crop_w: int,
    crop_h: int,
    output_w: int,
    output_h: int,
) -> str:
    return await _ops.crop_and_scale(
        input_path, output_path,
        crop_x, crop_y, crop_w, crop_h,
        output_w, output_h
    )


async def crop_pad_and_scale(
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
) -> str:
    return await _ops.crop_pad_and_scale(
        input_path, output_path,
        crop_x, crop_y, crop_w, crop_h,
        scale_w, scale_h,
        pad_top, pad_bottom, pad_left, pad_right,
        output_w, output_h,
    )