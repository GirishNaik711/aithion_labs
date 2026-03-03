from dataclasses import dataclass
from typing import Optional, Tuple


@dataclass
class CropParams:
    crop_x: int
    crop_y: int
    crop_width: int
    crop_height: int
    output_width: int
    output_height: int


@dataclass
class PaddedCropParams:
    """Crop parameters for tile-aware crop + scale + pad strategy (N-speaker mode)."""
    # What to crop from the source frame (absolute coordinates)
    crop_x: int
    crop_y: int
    crop_width: int
    crop_height: int
    # Intermediate scale (before padding)
    scale_width: int
    scale_height: int
    # Padding to add
    pad_top: int
    pad_bottom: int
    pad_left: int
    pad_right: int
    # Final output dimensions
    output_width: int
    output_height: int


def calculate_crop(
    source_width: int,
    source_height: int,
    target_width: int,
    target_height: int,
    face_x: Optional[float] = None,
    face_y: Optional[float] = None,
    eye_mid_y: Optional[float] = None,
    headroom_ratio: float = 0.30,
) -> CropParams:
    target_aspect = target_width / target_height
    source_aspect = source_width / source_height

    if target_aspect > source_aspect:
        # Target is wider — crop top/bottom
        crop_width = source_width
        crop_height = int(source_width / target_aspect)
    else:
        # Target is taller — crop left/right
        crop_height = source_height
        crop_width = int(source_height * target_aspect)

    # Horizontal: center on face (nose tip) if provided, otherwise center of frame
    center_x = int(face_x) if face_x is not None else source_width // 2
    crop_x = center_x - crop_width // 2

    # Vertical: use eye-based headroom anchoring when source has room to pan
    if eye_mid_y is not None and crop_height < source_height:
        # Place eyes at headroom_ratio from the top of the crop window
        crop_y = int(eye_mid_y - headroom_ratio * crop_height)
    elif face_y is not None:
        crop_y = int(face_y) - crop_height // 2
    else:
        crop_y = (source_height - crop_height) // 2

    # Clamp to boundaries
    crop_x = max(0, min(crop_x, source_width - crop_width))
    crop_y = max(0, min(crop_y, source_height - crop_height))

    return CropParams(
        crop_x=crop_x,
        crop_y=crop_y,
        crop_width=crop_width,
        crop_height=crop_height,
        output_width=target_width,
        output_height=target_height,
    )


# Standard variant definitions
VARIANT_SPECS = {
    "full_frame": (1920, 1080),
    "vertical":   (1080, 1920),
    "square":     (1080, 1080),
    "speaker_a":  (1080, 1920),
    "speaker_b":  (1080, 1920),
    "square_a":   (1080, 1080),
    "square_b":   (1080, 1080),
}


def get_speaker_variant_specs(speaker_index: int) -> dict:
    """Return {variant_type: (width, height)} for a given speaker index (N-speaker mode)."""
    return {
        f"speaker_{speaker_index}_vertical": (1080, 1920),
        f"speaker_{speaker_index}_square": (1080, 1080),
    }


def calculate_tile_crop_with_padding(
    tile_bounds: dict,
    face_x: Optional[float],
    target_width: int,
    target_height: int,
    crop_width_ratio: float = 0.80,
) -> PaddedCropParams:
    """
    Calculate a face-centered crop from a Zoom tile, then scale and pad to target dimensions.

    Instead of forcing a portrait/square aspect ratio inside a small landscape tile
    (which produces absurdly narrow strips), this crops a generous face-centered region
    from the tile, scales it to fill the target width, and pads vertically with black
    bars to reach the target height.

    Args:
        tile_bounds: dict with tile_x, tile_y, tile_w, tile_h (absolute frame coords)
        face_x: absolute x-coordinate of speaker's face (nose tip), or None for center
        target_width: desired output width (e.g. 1080)
        target_height: desired output height (e.g. 1920 for vertical, 1080 for square)
        crop_width_ratio: fraction of tile width to crop (default 0.80 for tighter framing)
    """
    tx = tile_bounds["tile_x"]
    ty = tile_bounds["tile_y"]
    tw = tile_bounds["tile_w"]
    th = tile_bounds["tile_h"]

    # Face-centered horizontal crop (use crop_width_ratio of tile width, full tile height)
    desired_crop_w = max(1, int(tw * crop_width_ratio))
    crop_h = th
    crop_y = ty  # always use full tile height

    # Center crop on face (converted to tile-relative, then back to absolute)
    if face_x is not None:
        rel_face_x = face_x - tx
        crop_x_rel = int(rel_face_x - desired_crop_w / 2)
    else:
        crop_x_rel = (tw - desired_crop_w) // 2

    # Clamp within tile bounds
    crop_x_rel = max(0, min(crop_x_rel, tw - desired_crop_w))
    crop_x = tx + crop_x_rel
    crop_w = desired_crop_w

    # Scale to fill target width
    scale_factor = target_width / crop_w
    scale_w = target_width
    scale_h = int(crop_h * scale_factor)
    # Ensure even dimensions for FFmpeg
    scale_h = scale_h + (scale_h % 2)

    if scale_h >= target_height:
        # Scaled image is taller than target — no padding needed, just crop+scale
        # Fall back to a standard crop that fits within the tile
        scale_h = target_height
        return PaddedCropParams(
            crop_x=crop_x, crop_y=crop_y,
            crop_width=crop_w, crop_height=crop_h,
            scale_width=scale_w, scale_height=scale_h,
            pad_top=0, pad_bottom=0, pad_left=0, pad_right=0,
            output_width=target_width, output_height=target_height,
        )

    # Pad to reach target height (40% top / 60% bottom — speaker sits in upper portion)
    total_pad = target_height - scale_h
    pad_top = int(total_pad * 0.40)
    pad_bottom = total_pad - pad_top
    # Ensure total adds up exactly
    pad_left = 0
    pad_right = 0

    return PaddedCropParams(
        crop_x=crop_x, crop_y=crop_y,
        crop_width=crop_w, crop_height=crop_h,
        scale_width=scale_w, scale_height=scale_h,
        pad_top=pad_top, pad_bottom=pad_bottom,
        pad_left=pad_left, pad_right=pad_right,
        output_width=target_width, output_height=target_height,
    )