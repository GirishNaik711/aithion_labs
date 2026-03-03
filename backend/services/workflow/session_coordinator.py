import json
import statistics
import os
import logging
from sqlalchemy.orm import Session

from backend.models.recording_session import RecordingSession
from backend.models.source_video import SourceVideo
from backend.models.clip import Clip
from backend.models.clip_variant import ClipVariant
from backend.nca.video_operations import VideoOperations
from backend.nca.media_utils import get_media_metadata
from backend.utils.crop_calculator import calculate_crop
from backend.services.storage.file_manager import FileManager

logger = logging.getLogger(__name__)


async def coordinate_session(session_id: str, db: Session) -> None:
    session = db.query(RecordingSession).filter(RecordingSession.id == session_id).first()
    if not session:
        return
    try:
        if session.session_type == "multi_cam":
            await _coordinate_multi_cam(session, db)
        elif session.session_type == "zoom_gallery":
            await _coordinate_zoom_gallery(session, db)
        session.status = "complete"
    except Exception as e:
        session.status = "failed"
        logger.error(f"Session coordinator failed: {e}", exc_info=True)
    db.commit()


async def _coordinate_multi_cam(session: RecordingSession, db: Session) -> None:
    videos = session.source_videos

    # Find master video: camera_role in ("wide", "combined"), fallback to earliest
    master = None
    for v in videos:
        if v.camera_role in ("wide", "combined"):
            master = v
            break
    if not master:
        master = min(videos, key=lambda v: v.created_at)

    # Load master's face_data.json
    face_data = _load_face_data_for_video(master)
    samples = face_data.get("samples", [])

    # Get approved clips for master video
    master_clips = (
        db.query(Clip)
        .filter(Clip.source_video_id == master.id, Clip.status == "approved")
        .order_by(Clip.start_time)
        .all()
    )

    if not master_clips:
        logger.warning("No approved clips found for master video")
        return

    # Process each non-master (speaker) camera
    for video in videos:
        if video.id == master.id:
            continue
        if not video.camera_role or not video.camera_role.startswith("speaker_"):
            continue

        # Parse speaker_index from camera_role (e.g. "speaker_2" -> 2)
        try:
            speaker_idx = int(video.camera_role.split("_")[1])
        except (IndexError, ValueError):
            logger.warning(f"Cannot parse speaker index from camera_role: {video.camera_role}")
            continue

        # Get video dimensions
        source_w = video.width
        source_h = video.height
        if not source_w or not source_h:
            metadata = await get_media_metadata(video.file_path)
            source_w = metadata.get("width") or 1920
            source_h = metadata.get("height") or 1080

        # Build clip folder base from project structure
        clips_dir = os.path.join(os.path.dirname(video.file_path), "..", "clips")

        for clip_idx, clip in enumerate(master_clips, start=1):
            # Look up this speaker's face position in the master's face data
            face_x, eye_y = _get_face_at_time(samples, speaker_idx, clip.start_time)
            if face_x is None:
                face_x = source_w / 2
            if eye_y is None:
                eye_y = source_h * 0.35

            # Compute crops
            crop_v = calculate_crop(source_w, source_h, 1080, 1920, face_x, None, eye_mid_y=eye_y)
            crop_sq = calculate_crop(source_w, source_h, 1080, 1080, face_x, None, eye_mid_y=eye_y)

            # Build output paths using same naming convention as render_variants
            clip_folder_name = f"clip_{clip_idx:02d}_{_format_folder_time(clip.start_time)}_{_format_folder_time(clip.end_time)}"
            version_dir = os.path.join(clips_dir, clip_folder_name, "v1")
            os.makedirs(version_dir, exist_ok=True)

            clip_duration = clip.duration or (clip.end_time - clip.start_time)

            # Render vertical
            out_vertical = os.path.join(version_dir, f"speaker_{speaker_idx}_vertical.mp4")
            await VideoOperations().crop_and_scale(
                video.file_path, out_vertical,
                crop_v.crop_x, crop_v.crop_y, crop_v.crop_width, crop_v.crop_height,
                crop_v.output_width, crop_v.output_height,
                start=clip.start_time, duration=clip_duration,
            )

            # Render square
            out_square = os.path.join(version_dir, f"speaker_{speaker_idx}_square.mp4")
            await VideoOperations().crop_and_scale(
                video.file_path, out_square,
                crop_sq.crop_x, crop_sq.crop_y, crop_sq.crop_width, crop_sq.crop_height,
                crop_sq.output_width, crop_sq.output_height,
                start=clip.start_time, duration=clip_duration,
            )

            # Create ClipVariant records
            db.add(ClipVariant(
                clip_id=clip.id,
                variant_type=f"speaker_{speaker_idx}_vertical",
                aspect_ratio="1080:1920",
                crop_x=crop_v.crop_x, crop_y=crop_v.crop_y,
                crop_width=crop_v.crop_width, crop_height=crop_v.crop_height,
                output_width=crop_v.output_width, output_height=crop_v.output_height,
                raw_clip_path=out_vertical,
                version=1,
                status="rendered",
            ))
            db.add(ClipVariant(
                clip_id=clip.id,
                variant_type=f"speaker_{speaker_idx}_square",
                aspect_ratio="1080:1080",
                crop_x=crop_sq.crop_x, crop_y=crop_sq.crop_y,
                crop_width=crop_sq.crop_width, crop_height=crop_sq.crop_height,
                output_width=crop_sq.output_width, output_height=crop_sq.output_height,
                raw_clip_path=out_square,
                version=1,
                status="rendered",
            ))

        db.commit()
        logger.info(f"Multi-cam: rendered {len(master_clips)} clips for {video.camera_role}")


async def _coordinate_zoom_gallery(session: RecordingSession, db: Session) -> None:
    videos = session.source_videos
    if not videos:
        return
    video = videos[0]

    # Load face_data.json
    face_data = _load_face_data_for_video(video)
    samples = face_data.get("samples", [])

    # Collect unique speaker_index values
    speaker_indices = set()
    for sample in samples:
        for sp in sample.get("speakers", []):
            idx = sp.get("speaker_index")
            if idx is not None:
                speaker_indices.add(idx)

    if not speaker_indices:
        logger.warning("No speaker indices found in face data for zoom gallery")
        return

    # Get video dimensions
    source_w = video.width
    source_h = video.height
    if not source_w or not source_h:
        metadata = await get_media_metadata(video.file_path)
        source_w = metadata.get("width") or 1920
        source_h = metadata.get("height") or 1080

    # Get approved clips
    clips = (
        db.query(Clip)
        .filter(Clip.source_video_id == video.id, Clip.status == "approved")
        .order_by(Clip.start_time)
        .all()
    )

    if not clips:
        logger.warning("No approved clips found for zoom gallery video")
        return

    clips_dir = os.path.join(os.path.dirname(video.file_path), "..", "clips")

    for clip_idx, clip in enumerate(clips, start=1):
        clip_duration = clip.duration or (clip.end_time - clip.start_time)
        clip_folder_name = f"clip_{clip_idx:02d}_{_format_folder_time(clip.start_time)}_{_format_folder_time(clip.end_time)}"
        version_dir = os.path.join(clips_dir, clip_folder_name, "v1")
        os.makedirs(version_dir, exist_ok=True)

        for speaker_idx in sorted(speaker_indices):
            face_x, eye_y = _median_face_in_window(samples, speaker_idx, clip.start_time, clip.end_time)
            if face_x is None:
                face_x = source_w / 2
            if eye_y is None:
                eye_y = source_h * 0.35

            # Compute crops
            crop_v = calculate_crop(source_w, source_h, 1080, 1920, face_x, None, eye_mid_y=eye_y)
            crop_sq = calculate_crop(source_w, source_h, 1080, 1080, face_x, None, eye_mid_y=eye_y)

            # Render vertical
            out_vertical = os.path.join(version_dir, f"speaker_{speaker_idx}_vertical.mp4")
            await VideoOperations().crop_and_scale(
                video.file_path, out_vertical,
                crop_v.crop_x, crop_v.crop_y, crop_v.crop_width, crop_v.crop_height,
                crop_v.output_width, crop_v.output_height,
                start=clip.start_time, duration=clip_duration,
            )

            # Render square
            out_square = os.path.join(version_dir, f"speaker_{speaker_idx}_square.mp4")
            await VideoOperations().crop_and_scale(
                video.file_path, out_square,
                crop_sq.crop_x, crop_sq.crop_y, crop_sq.crop_width, crop_sq.crop_height,
                crop_sq.output_width, crop_sq.output_height,
                start=clip.start_time, duration=clip_duration,
            )

            # Create ClipVariant records
            db.add(ClipVariant(
                clip_id=clip.id,
                variant_type=f"speaker_{speaker_idx}_vertical",
                aspect_ratio="1080:1920",
                crop_x=crop_v.crop_x, crop_y=crop_v.crop_y,
                crop_width=crop_v.crop_width, crop_height=crop_v.crop_height,
                output_width=crop_v.output_width, output_height=crop_v.output_height,
                raw_clip_path=out_vertical,
                version=1,
                status="rendered",
            ))
            db.add(ClipVariant(
                clip_id=clip.id,
                variant_type=f"speaker_{speaker_idx}_square",
                aspect_ratio="1080:1080",
                crop_x=crop_sq.crop_x, crop_y=crop_sq.crop_y,
                crop_width=crop_sq.crop_width, crop_height=crop_sq.crop_height,
                output_width=crop_sq.output_width, output_height=crop_sq.output_height,
                raw_clip_path=out_square,
                version=1,
                status="rendered",
            ))

        db.commit()
        logger.info(f"Zoom gallery: rendered {len(speaker_indices)} speakers for clip {clip_idx}")


def _get_face_at_time(samples, speaker_index, timestamp):
    if not samples:
        return None, None
    best = min(samples, key=lambda s: abs(s.get("timestamp", 0) - timestamp))
    for sp in best.get("speakers", []):
        if sp.get("speaker_index") == speaker_index:
            return sp.get("nose_tip_x"), sp.get("eye_mid_y")
    return None, None


def _median_face_in_window(samples, speaker_index, start_time, end_time):
    window = [s for s in samples if start_time - 2 <= s.get("timestamp", 0) <= end_time + 2]
    xs, ys = [], []
    for s in window:
        for sp in s.get("speakers", []):
            if sp.get("speaker_index") == speaker_index:
                if "nose_tip_x" in sp:
                    xs.append(sp["nose_tip_x"])
                if "eye_mid_y" in sp:
                    ys.append(sp["eye_mid_y"])
    if xs:
        return statistics.median(xs), statistics.median(ys) if ys else None
    return None, None


def _load_face_data_for_video(video: SourceVideo) -> dict:
    metadata_dir = os.path.join(os.path.dirname(video.file_path), "..", "metadata")
    face_path = os.path.join(metadata_dir, f"{video.id}_faces.json")
    if not os.path.exists(face_path):
        return {}
    with open(face_path, "r") as f:
        data = json.load(f)
    if isinstance(data, list):
        return {"samples": data, "summary": {}, "segments": []}
    return data


def _format_folder_time(seconds: float) -> str:
    m = int(seconds // 60)
    s = int(seconds % 60)
    return f"{m}m{s:02d}s"
