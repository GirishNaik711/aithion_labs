#backend/services/workflow/processors/render_variants.py
import os
import json
import logging
import re
from sqlalchemy.orm import Session

from backend.config import settings
from backend.models.source_video import SourceVideo
from backend.models.clip import Clip
from backend.models.clip_variant import ClipVariant
from backend.services.workflow.stages import WorkflowStage
from backend.services.workflow.task_runner import register_processor
from backend.utils.crop_calculator import (
    calculate_crop, VARIANT_SPECS, get_speaker_variant_specs,
    PaddedCropParams,
)

logger = logging.getLogger(__name__)


@register_processor(WorkflowStage.RENDER_VARIANTS)
async def process_render_variants(source_video_id: str, workflow_id: str, db: Session):
    video = db.query(SourceVideo).filter(SourceVideo.id == source_video_id).first()
    if not video:
        raise ValueError(f"Source video {source_video_id} not found")

    clips = db.query(Clip).filter(
        Clip.source_video_id == source_video_id,
        Clip.status == "approved",
    ).all()

    if not clips:
        logger.warning("No approved clips to render")
        return

    clips_dir = os.path.join(os.path.dirname(video.file_path), "..", "clips")
    os.makedirs(clips_dir, exist_ok=True)

    metadata_dir = os.path.join(os.path.dirname(video.file_path), "..", "metadata")
    face_data = _load_face_data(metadata_dir, video.id)

    source_w = video.width or 1920
    source_h = video.height or 1080
    is_multi = bool(video.is_multi_speaker)

    # Get brand caption preferences
    project = video.project
    brand = project.brand if project else None
    prefs = brand.preferences if brand else None

    caption_font = prefs.caption_font if prefs else "Arial"
    caption_color = prefs.caption_color if prefs else "#FFFFFF"
    caption_bg = prefs.caption_background_color if prefs else "#000000"
    caption_size = prefs.caption_size if prefs else 48
    caption_position = prefs.caption_position if prefs else "bottom"

    # Check if SRT exists for captioning
    srt_path = video.transcript_srt_path
    has_srt = srt_path and os.path.exists(srt_path)

    # Build variant list
    # N-speaker mode: only full_frame for the group shot (vertical/square are in speaker_N/ folders)
    variants_to_render = ["full_frame"] if is_multi else ["full_frame", "vertical", "square"]
    n_speaker_variants = []  # (variant_type, target_w, target_h, speaker_index)

    if is_multi and face_data:
        # N-speaker mode: build per-speaker variants from face data
        speaker_list = face_data.get("summary", {}).get("speakers", [])
        for sp in speaker_list:
            idx = sp["index"]
            for vtype, (tw, th) in get_speaker_variant_specs(idx).items():
                n_speaker_variants.append((vtype, tw, th, idx))
        logger.info("N-speaker mode: %d speakers → %d extra variants", len(speaker_list), len(n_speaker_variants))
    else:
        # Standard 2-speaker mode (unchanged)
        any_has_one_speaker = any(c.speakers_detected and c.speakers_detected >= 1 for c in clips)
        any_has_two_speakers = any(c.speakers_detected and c.speakers_detected > 1 for c in clips)

        # Fallback: if face data says 2 speakers but no clip has it set, use face data
        if not any_has_two_speakers and face_data:
            face_summary_count = face_data.get("summary", {}).get("speakers_count", 0)
            if face_summary_count >= 2:
                any_has_two_speakers = True
                logger.info("speakers_detected not set on clips; using face_data summary (speakers_count=%d)", face_summary_count)
            if face_summary_count >= 1:
                any_has_one_speaker = True

        if any_has_one_speaker:
            variants_to_render.extend(["speaker_a", "square_a"])
        if any_has_two_speakers:
            variants_to_render.extend(["speaker_b", "square_b"])

    use_nca = settings.PROCESSING_BACKEND == "nca"

    for clip in clips:
        clip_index = clips.index(clip) + 1
        clip_folder_name = f"clip_{clip_index:02d}_{_format_folder_time(clip.start_time)}_{_format_folder_time(clip.end_time)}"
        clip_dir = os.path.join(clips_dir, clip_folder_name)
        os.makedirs(clip_dir, exist_ok=True)

        # Determine version number
        existing_versions = db.query(ClipVariant).filter(
            ClipVariant.clip_id == clip.id
        ).all()
        version = _next_version(existing_versions)
        version_dir = os.path.join(clip_dir, f"v{version}")
        os.makedirs(version_dir, exist_ok=True)

        # Step 1: Cut raw clip
        raw_clip_path = os.path.join(version_dir, "raw.mp4")
        if use_nca:
            from backend.nca.nca_operations import nca_cut_segment
            await nca_cut_segment(video.file_path, raw_clip_path, clip.start_time, clip.end_time)
        else:
            from backend.nca.video_operations import VideoOperations
            await VideoOperations().cut_segment(video.file_path, raw_clip_path, clip.start_time, clip.end_time)

        # Step 2: Generate clip-specific SRT (time-shifted to start at 0)
        clip_srt_path = None
        if has_srt:
            clip_srt_path = os.path.join(version_dir, "captions.srt")
            _generate_clip_srt(srt_path, clip_srt_path, clip.start_time, clip.end_time)

        # Step 3: Render standard variants (full_frame, vertical, square, speaker_a/b)
        for variant_type in variants_to_render:
            target_w, target_h = VARIANT_SPECS[variant_type]
            await _render_single_variant(
                raw_clip_path, version_dir, variant_type,
                target_w, target_h,
                face_data, clip, source_w, source_h,
                use_nca, clip_srt_path,
                caption_font, caption_color, caption_bg, caption_size, caption_position,
                db, version,
            )

        # Step 4: Render N-speaker variants (per-speaker sub-folders)
        for variant_type, target_w, target_h, speaker_idx in n_speaker_variants:
            # Create speaker sub-folder
            speaker_folder = os.path.join(version_dir, f"speaker_{speaker_idx}")
            os.makedirs(speaker_folder, exist_ok=True)

            # Get face coords for this speaker from summary
            face_x, face_y, eye_mid_y = _get_speaker_n_face_coords(face_data, speaker_idx, source_w, source_h)

            # Tile-scoped crop: portrait/square strip within the speaker's tile, no black bars
            tile_bounds = _get_tile_bounds_for_speaker(face_data, speaker_idx)
            if tile_bounds:
                tile_crop = _calculate_tile_scoped_crop(
                    tile_bounds, (face_x, face_y, eye_mid_y), target_w, target_h,
                )
                await _render_single_variant(
                    raw_clip_path, speaker_folder, variant_type,
                    target_w, target_h,
                    face_data, clip, source_w, source_h,
                    use_nca, clip_srt_path,
                    caption_font, caption_color, caption_bg, caption_size, caption_position,
                    db, version,
                    override_crop=tile_crop,
                )
            else:
                await _render_single_variant(
                    raw_clip_path, speaker_folder, variant_type,
                    target_w, target_h,
                    face_data, clip, source_w, source_h,
                    use_nca, clip_srt_path,
                    caption_font, caption_color, caption_bg, caption_size, caption_position,
                    db, version,
                    override_face_coords=(face_x, face_y, eye_mid_y),
                )

        clip.status = "rendered"

    db.commit()
    logger.info(f"Rendered variants v{version} for {len(clips)} clips")


async def _render_single_variant(
    raw_clip_path: str, output_dir: str, variant_type: str,
    target_w: int, target_h: int,
    face_data: dict, clip, source_w: float, source_h: float,
    use_nca: bool, clip_srt_path: str,
    caption_font: str, caption_color: str, caption_bg: str, caption_size: int, caption_position: str,
    db, version: int,
    override_face_coords=None,
    override_crop=None,
):
    """Render a single variant (raw + captioned + thumbnail) and save a ClipVariant record."""
    if override_crop:
        crop = override_crop
    elif override_face_coords:
        face_x, face_y, eye_mid_y = override_face_coords
        crop = calculate_crop(source_w, source_h, target_w, target_h, face_x, face_y, eye_mid_y=eye_mid_y)
    else:
        face_x, face_y, eye_mid_y = _get_face_center_and_eye(face_data, clip, variant_type, source_w, source_h)
        crop = calculate_crop(source_w, source_h, target_w, target_h, face_x, face_y, eye_mid_y=eye_mid_y)

    # Determine output filename — for N-speaker variants, use clean names inside speaker folders
    if re.match(r"speaker_\d+_(vertical|square)", variant_type):
        # e.g. "speaker_1_vertical" -> "vertical.mp4" inside speaker_1/ folder
        file_base = variant_type.split("_", 2)[-1]  # "vertical" or "square"
    else:
        file_base = variant_type

    raw_variant_path = os.path.join(output_dir, f"{file_base}.mp4")

    # Dynamic segmented path: square, vertical, and per-speaker variants with 2+ distinct segments
    rendered_dynamically = False
    if variant_type in ("square", "vertical", "speaker_a", "speaker_b", "square_a", "square_b"):
        segments = face_data.get("segments", [])
        overlapping = _get_overlapping_segments(segments, clip.start_time, clip.end_time)
        if len(overlapping) >= 2:
            rendered_dynamically = await _render_segmented_variant(
                raw_clip_path, raw_variant_path, overlapping,
                variant_type, source_w, source_h, use_nca, output_dir,
            )

    if not rendered_dynamically:
        if isinstance(crop, PaddedCropParams) and (crop.pad_top or crop.pad_bottom or crop.pad_left or crop.pad_right):
            # N-speaker tile crop+pad path
            from backend.nca.video_operations import VideoOperations
            await VideoOperations().crop_pad_and_scale(
                raw_clip_path, raw_variant_path,
                crop.crop_x, crop.crop_y, crop.crop_width, crop.crop_height,
                crop.scale_width, crop.scale_height,
                crop.pad_top, crop.pad_bottom, crop.pad_left, crop.pad_right,
                crop.output_width, crop.output_height,
            )
        elif use_nca:
            from backend.nca.nca_operations import nca_crop_and_scale
            await nca_crop_and_scale(
                raw_clip_path, raw_variant_path,
                crop.crop_x, crop.crop_y, crop.crop_width, crop.crop_height,
                crop.output_width, crop.output_height,
            )
        else:
            from backend.nca.video_operations import VideoOperations
            await VideoOperations().crop_and_scale(
                raw_clip_path, raw_variant_path,
                crop.crop_x, crop.crop_y, crop.crop_width, crop.crop_height,
                crop.output_width, crop.output_height,
            )

    # Captioned variant
    captioned_path = None
    if clip_srt_path and os.path.exists(clip_srt_path):
        captioned_path = os.path.join(output_dir, f"{file_base}_captioned.mp4")
        try:
            _ASS_PLAY_RES_Y = 288
            _TARGET_PX = 60
            scaled_caption_size = max(8, int(_TARGET_PX * _ASS_PLAY_RES_Y / crop.output_height))

            if use_nca:
                from backend.nca.nca_operations import nca_caption_video
                await nca_caption_video(
                    raw_variant_path, clip_srt_path, captioned_path,
                    font=caption_font, font_size=scaled_caption_size,
                    font_color=caption_color, background_color=caption_bg,
                    position=caption_position,
                )
            else:
                from backend.services.video.captioner import VideoCaptioner, CaptionStyle
                captioner = VideoCaptioner()
                style = CaptionStyle(
                    font=caption_font, color=caption_color,
                    background_color=caption_bg, size=scaled_caption_size,
                    position=caption_position,
                )
                await captioner.add_captions(raw_variant_path, captioned_path, clip_srt_path, style)
        except Exception as e:
            logger.warning(f"Captioning failed for {variant_type}: {e}")
            captioned_path = None

    # Thumbnail
    thumb_path = os.path.join(output_dir, f"{file_base}_thumb.jpg")
    try:
        if use_nca:
            from backend.nca.nca_operations import nca_extract_thumbnail
            await nca_extract_thumbnail(raw_variant_path, thumb_path, 0.5)
        else:
            from backend.nca.video_operations import VideoOperations
            await VideoOperations().extract_frame(raw_variant_path, thumb_path, 0.5)
    except Exception:
        thumb_path = None

    variant = ClipVariant(
        clip_id=clip.id,
        variant_type=variant_type,
        aspect_ratio=f"{target_w}:{target_h}",
        crop_x=crop.crop_x, crop_y=crop.crop_y,
        crop_width=crop.crop_width, crop_height=crop.crop_height,
        output_width=crop.output_width, output_height=crop.output_height,
        raw_clip_path=raw_variant_path,
        captioned_clip_path=captioned_path,
        thumbnail_path=thumb_path,
        version=version,
        status="rendered",
    )
    db.add(variant)


def _get_overlapping_segments(segments: list, clip_start: float, clip_end: float) -> list:
    """
    Return segments that overlap the clip's time range, augmented with
    clip-relative start/end keys (clip_seg_start, clip_seg_end).
    """
    clip_duration = clip_end - clip_start
    overlapping = []
    for seg in segments:
        if seg["end_time"] <= clip_start or seg["start_time"] >= clip_end:
            continue
        clip_seg_start = max(0.0, seg["start_time"] - clip_start)
        clip_seg_end = min(clip_duration, seg["end_time"] - clip_start)
        if clip_seg_end <= clip_seg_start:
            continue
        result = dict(seg)
        result["clip_seg_start"] = clip_seg_start
        result["clip_seg_end"] = clip_seg_end
        overlapping.append(result)
    return overlapping


def _get_face_coords_from_segment(seg: dict, variant_type: str, source_w: float):
    """Return (face_x, eye_mid_y) for a segment and variant type."""
    speaker_type = seg.get("speaker_type", "none")
    eye_mid_y = seg.get("eye_mid_y")

    if variant_type in ("square", "vertical"):
        face_x = seg.get("face_x")
        if face_x is None:
            face_x = source_w / 2
        return face_x, eye_mid_y

    if variant_type in ("speaker_a", "square_a"):
        face_x = (
            seg.get("face_a_x")
            or (seg.get("face_x") if speaker_type == "a" else None)
            or source_w * 0.25
        )
        eye_mid_y = seg.get("eye_a_y") or eye_mid_y
        return face_x, eye_mid_y

    if variant_type in ("speaker_b", "square_b"):
        face_x = (
            seg.get("face_b_x")
            or (seg.get("face_x") if speaker_type == "b" else None)
            or source_w * 0.75
        )
        eye_mid_y = seg.get("eye_b_y") or eye_mid_y
        return face_x, eye_mid_y

    # full_frame fallback
    face_x = seg.get("face_x") or source_w / 2
    return face_x, eye_mid_y


async def _render_segmented_variant(
    raw_clip_path: str,
    output_path: str,
    overlapping_segs: list,
    variant_type: str,
    source_w: float,
    source_h: float,
    use_nca: bool,
    version_dir: str,
) -> bool:
    """
    Render each overlapping segment with its own crop, then concatenate.
    Returns True on success, False to trigger static crop fallback.
    """
    temp_files = []
    try:
        for i, seg in enumerate(overlapping_segs):
            clip_seg_start = seg["clip_seg_start"]
            clip_seg_end = seg["clip_seg_end"]
            seg_duration = clip_seg_end - clip_seg_start

            target_w, target_h = VARIANT_SPECS[variant_type]
            face_x, eye_mid_y = _get_face_coords_from_segment(seg, variant_type, source_w)
            crop = calculate_crop(source_w, source_h, target_w, target_h, face_x, None, eye_mid_y=eye_mid_y)

            seg_path = os.path.join(version_dir, f"_{variant_type}_seg{i}.mp4")
            temp_files.append(seg_path)

            if use_nca:
                from backend.nca.nca_operations import nca_crop_and_scale
                await nca_crop_and_scale(
                    raw_clip_path, seg_path,
                    crop.crop_x, crop.crop_y, crop.crop_width, crop.crop_height,
                    crop.output_width, crop.output_height,
                    start=clip_seg_start, duration=seg_duration,
                )
            else:
                from backend.nca.video_operations import VideoOperations
                await VideoOperations().crop_and_scale(
                    raw_clip_path, seg_path,
                    crop.crop_x, crop.crop_y, crop.crop_width, crop.crop_height,
                    crop.output_width, crop.output_height,
                    start=clip_seg_start, duration=seg_duration,
                )

        if use_nca:
            from backend.nca.nca_operations import nca_concatenate
            await nca_concatenate(temp_files, output_path)
        else:
            from backend.nca.video_operations import VideoOperations
            await VideoOperations().concatenate_videos(temp_files, output_path)

        return True

    except Exception as e:
        logger.warning(f"Segmented rendering failed for {variant_type}: {e}")
        return False
    finally:
        for f in temp_files:
            try:
                os.remove(f)
            except OSError:
                pass


def _next_version(existing_variants: list) -> int:
    if not existing_variants:
        return 1
    return max(v.version or 1 for v in existing_variants) + 1


def _generate_clip_srt(source_srt_path: str, output_path: str, clip_start: float, clip_end: float):
    """Extract and time-shift SRT entries that fall within the clip's time range."""
    with open(source_srt_path, "r", encoding="utf-8") as f:
        content = f.read()

    blocks = content.strip().split("\n\n")
    clip_entries = []
    index = 1

    for block in blocks:
        lines = block.strip().split("\n")
        if len(lines) < 3:
            continue

        time_line = lines[1]
        try:
            start_str, end_str = time_line.split(" --> ")
            start_sec = _srt_to_seconds(start_str.strip())
            end_sec = _srt_to_seconds(end_str.strip())
        except (ValueError, IndexError):
            continue

        # Check overlap with clip range
        if end_sec <= clip_start or start_sec >= clip_end:
            continue

        # Clamp and shift to clip-relative time
        shifted_start = max(0, start_sec - clip_start)
        shifted_end = min(clip_end - clip_start, end_sec - clip_start)

        text = "\n".join(lines[2:])
        clip_entries.append(f"{index}\n{_seconds_to_srt(shifted_start)} --> {_seconds_to_srt(shifted_end)}\n{text}")
        index += 1

    with open(output_path, "w", encoding="utf-8") as f:
        f.write("\n\n".join(clip_entries) + "\n")


def _srt_to_seconds(time_str: str) -> float:
    time_str = time_str.replace(",", ".")
    parts = time_str.split(":")
    h, m = int(parts[0]), int(parts[1])
    s = float(parts[2])
    return h * 3600 + m * 60 + s


def _seconds_to_srt(seconds: float) -> str:
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int((seconds % 1) * 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _load_face_data(metadata_dir: str, video_id: str) -> dict:
    """
    Load face data JSON. Returns a dict with 'samples' and 'summary' keys (new format),
    or wraps legacy list format as {'samples': [...], 'summary': {}}.
    """
    face_path = os.path.join(metadata_dir, f"{video_id}_faces.json")
    if not os.path.exists(face_path):
        return {}
    with open(face_path, "r") as f:
        data = json.load(f)
    # Handle legacy list format: [{timestamp, faces, primary_center}, ...]
    if isinstance(data, list):
        return {"samples": data, "summary": {}}
    return data


def _get_face_center_and_eye(face_data, clip, variant_type, source_w, source_h):
    """
    Return (face_x, face_y, eye_mid_y) for the given variant type.

    Lookup priority per variant:
      speaker_a  -> summary.speaker_a_nose_x / speaker_a_eye_y
      speaker_b  -> summary.speaker_b_nose_x / speaker_b_eye_y
      others     -> summary.midpoint_x / midpoint_eye_y

    Falls back to closest sample, then frame center.
    """
    summary = face_data.get("summary", {}) if face_data else {}
    samples = face_data.get("samples", []) if face_data else []

    # --- New format: use summary ---
    if summary:
        if variant_type == "speaker_a" and summary.get("speaker_a_nose_x"):
            return (
                summary["speaker_a_nose_x"],
                None,
                summary.get("speaker_a_eye_y"),
            )
        if variant_type == "speaker_b" and summary.get("speaker_b_nose_x"):
            b_x = summary["speaker_b_nose_x"]
            a_x = summary.get("speaker_a_nose_x")
            if a_x is not None and abs(b_x - a_x) < source_w * 0.15:
                logger.warning("speaker_b_nose_x (%.0f) too close to speaker_a (%.0f), using right-quarter fallback", b_x, a_x)
                return (source_w * 0.75, None, summary.get("speaker_b_eye_y"))
            return (b_x, None, summary.get("speaker_b_eye_y"))
        # square_a uses the same summary fields as speaker_a
        if variant_type == "square_a" and summary.get("speaker_a_nose_x"):
            return (
                summary["speaker_a_nose_x"],
                None,
                summary.get("speaker_a_eye_y"),
            )
        # square_b uses the same summary fields as speaker_b
        if variant_type == "square_b" and summary.get("speaker_b_nose_x"):
            b_x = summary["speaker_b_nose_x"]
            a_x = summary.get("speaker_a_nose_x")
            if a_x is not None and abs(b_x - a_x) < source_w * 0.15:
                logger.warning("square_b: speaker_b_nose_x (%.0f) too close to speaker_a (%.0f), using right-quarter fallback", b_x, a_x)
                return (source_w * 0.75, None, summary.get("speaker_b_eye_y"))
            return (b_x, None, summary.get("speaker_b_eye_y"))
        # full_frame, vertical, square — use midpoint
        if summary.get("midpoint_x"):
            return (
                summary["midpoint_x"],
                None,
                summary.get("midpoint_eye_y"),
            )

    # --- Fallback: closest sample ---
    if samples:
        best = min(samples, key=lambda s: abs(s.get("timestamp", 0) - clip.start_time))

        # New sample format
        if variant_type == "speaker_a" and best.get("speaker_a"):
            sp = best["speaker_a"]
            return sp["nose_tip_x"], None, sp.get("eye_mid_y")
        if variant_type == "speaker_b" and best.get("speaker_b"):
            sp = best["speaker_b"]
            return sp["nose_tip_x"], None, sp.get("eye_mid_y")
        # square_a sample fallback — same lookup as speaker_a
        if variant_type == "square_a" and best.get("speaker_a"):
            sp = best["speaker_a"]
            return sp["nose_tip_x"], None, sp.get("eye_mid_y")
        # square_b sample fallback — same lookup as speaker_b
        if variant_type == "square_b" and best.get("speaker_b"):
            sp = best["speaker_b"]
            return sp["nose_tip_x"], None, sp.get("eye_mid_y")
        if best.get("speaker_a"):
            sp = best["speaker_a"]
            return sp["nose_tip_x"], None, sp.get("eye_mid_y")

        # Legacy sample format
        center = best.get("primary_center")
        if center:
            return center[0], center[1], None

    return source_w / 2, source_h / 2, None


def _get_tile_bounds_for_speaker(face_data: dict, speaker_index: int) -> dict:
    """Look up tile_bounds for a specific speaker. Returns dict or None."""
    if not face_data:
        return None
    tile_bounds_list = face_data.get("tile_bounds")
    if not tile_bounds_list:
        return None
    for tb in tile_bounds_list:
        if tb.get("speaker_index") == speaker_index:
            return tb
    return None


def _calculate_tile_scoped_crop(tile_bounds: dict, speaker_coords: tuple, target_w: int, target_h: int):
    """
    Calculate crop scoped to a speaker's tile, then offset back to absolute frame coordinates.

    Args:
        tile_bounds: dict with tile_x, tile_y, tile_w, tile_h
        speaker_coords: (face_x, face_y, eye_mid_y) in absolute frame coordinates
        target_w, target_h: desired output dimensions

    Returns:
        CropParams with absolute frame coordinates for a single FFmpeg pass.
    """
    face_x, face_y, eye_mid_y = speaker_coords
    tx, ty, tw, th = tile_bounds["tile_x"], tile_bounds["tile_y"], tile_bounds["tile_w"], tile_bounds["tile_h"]

    # Convert absolute face coords to tile-relative
    rel_x = (face_x - tx) if face_x is not None else None
    rel_y = (face_y - ty) if face_y is not None else None
    rel_eye_y = (eye_mid_y - ty) if eye_mid_y is not None else None

    # Calculate crop within the tile's coordinate space
    crop = calculate_crop(tw, th, target_w, target_h, rel_x, rel_y, eye_mid_y=rel_eye_y)

    # Offset result back to absolute frame coordinates
    crop.crop_x += tx
    crop.crop_y += ty

    return crop


def _get_speaker_n_face_coords(face_data: dict, speaker_index: int, source_w: float, source_h: float):
    """
    Return (face_x, face_y, eye_mid_y) for speaker N from the summary's speakers list.
    Falls back to evenly distributing speakers across the frame.
    """
    summary = face_data.get("summary", {}) if face_data else {}
    speakers = summary.get("speakers", [])

    for sp in speakers:
        if sp.get("index") == speaker_index:
            return sp.get("nose_x"), None, sp.get("eye_y")

    # Fallback: distribute evenly across frame width
    n_speakers = len(speakers) or 1
    x = source_w * (speaker_index / (n_speakers + 1))
    return x, source_h / 2, None


def _format_folder_time(seconds: float) -> str:
    """Format seconds as '5m30s' for folder names."""
    m = int(seconds // 60)
    s = int(seconds % 60)
    return f"{m}m{s:02d}s"