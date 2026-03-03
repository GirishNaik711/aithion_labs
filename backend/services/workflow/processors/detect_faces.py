import math
import os
import json
import logging
import shutil
import statistics
from sqlalchemy.orm import Session

from backend.models.source_video import SourceVideo
from backend.services.workflow.stages import WorkflowStage
from backend.services.workflow.task_runner import register_processor
from backend.utils.face_detector import detect_faces_in_frame

logger = logging.getLogger(__name__)

SAMPLE_INTERVAL_SECONDS = 2.0
MAX_SAMPLES = 60          # cap for long videos — ~2 min of source at 2s interval
JUMP_THRESHOLD_RATIO = 0.20
SMOOTH_WINDOW = 3
BATCH_SCALE_WIDTH = 640   # width used by extract_frames_batch; must match call below
MIN_SPEAKER_SEPARATION_RATIO = 0.20  # speaker_b must be ≥20% of frame width from speaker_a


def _validate_speaker_b(speaker_a_x, speaker_b_x, speakers_list, frame_width):
    """
    Check speaker_b has sufficient separation from speaker_a.
    Returns a replacement speaker dict from speakers_list, or None if:
      - current assignment is valid (return None, caller keeps original)
      - no valid candidate exists (return None, caller drops speaker_b)
    Returns dict if a better rightmost candidate was found.
    """
    min_sep = MIN_SPEAKER_SEPARATION_RATIO * frame_width

    # Current assignment is valid
    if abs(speaker_b_x - speaker_a_x) >= min_sep:
        return None  # keep as-is

    # Too close — search speakers list for rightmost face with adequate separation
    best = None
    for sp in speakers_list:
        if abs(sp["nose_tip_x"] - speaker_a_x) >= min_sep:
            if best is None or sp["nose_tip_x"] > best["nose_tip_x"]:
                best = sp
    return best  # dict if found, None if no valid candidate


@register_processor(WorkflowStage.DETECT_FACES)
async def process_detect_faces(source_video_id: str, workflow_id: str, db: Session):
    video = db.query(SourceVideo).filter(SourceVideo.id == source_video_id).first()
    if not video:
        raise ValueError(f"Source video {source_video_id} not found")

    duration = video.duration or 0
    if duration <= 0:
        logger.warning("Video duration is 0, skipping face detection")
        return

    num_samples = max(4, min(MAX_SAMPLES, int(math.floor(duration / SAMPLE_INTERVAL_SECONDS))))
    # Spread samples evenly across the full duration when capped
    interval = duration / num_samples
    sample_times = [min(interval * i, duration - 0.1) for i in range(num_samples)]

    logger.info(
        "DETECT_FACES starting — file=%s  duration=%.1fs  samples=%d  interval=%.1fs",
        video.filename, duration, num_samples, SAMPLE_INTERVAL_SECONDS,
    )

    metadata_dir = os.path.join(os.path.dirname(video.file_path), "..", "metadata")
    os.makedirs(metadata_dir, exist_ok=True)

    source_w = video.width or 1920
    # Scale factor: batch frames are extracted at BATCH_SCALE_WIDTH px wide
    batch_coord_scale = source_w / BATCH_SCALE_WIDTH

    samples = []

    # --- Attempt batch extraction (Option A + B) ---
    tmp_dir = os.path.join(metadata_dir, "face_frames_tmp")
    batch_succeeded = False
    extracted_files: list = []

    try:
        from backend.config import settings
        fps_fraction = f"1/{SAMPLE_INTERVAL_SECONDS:.0f}"
        logger.info("  extracting %d frames in single FFmpeg pass ...", num_samples)

        if settings.PROCESSING_BACKEND == "nca":
            from backend.nca.nca_operations import nca_extract_frames_batch
            extracted_files = await nca_extract_frames_batch(
                video.file_path, tmp_dir, "frame_%04d.jpg",
                fps_fraction=fps_fraction, scale_width=640,
            )
        else:
            from backend.nca.video_operations import VideoOperations
            extracted_files = await VideoOperations().extract_frames_batch(
                video.file_path, tmp_dir, "frame_%04d.jpg",
                fps_fraction=fps_fraction, scale_width=640,
            )

        # Limit to num_samples (fps filter covers the full video duration)
        extracted_files = extracted_files[:num_samples]
        batch_succeeded = True

    except Exception as batch_err:
        logger.warning(
            "Batch frame extraction failed (%s) — falling back to per-frame extraction",
            batch_err,
        )

    if batch_succeeded and extracted_files:
        # --- Process frames extracted by the batch pass ---
        # frame_NNNN.jpg produced by the fps filter: frame N (1-indexed) corresponds
        # to timestamp (N-1) * SAMPLE_INTERVAL_SECONDS (e.g. frame_0001 -> t=0).
        for idx, frame_path in enumerate(extracted_files, start=1):
            ts = sample_times[idx - 1]
            try:
                result = detect_faces_in_frame(frame_path)

                face_detail = ""
                if result.speaker_a:
                    a = result.speaker_a
                    face_detail += (
                        f"  A(nose={a.nose_tip_x:.0f},{a.nose_tip_y:.0f}"
                        f" eye_y={a.eye_mid_y:.0f})"
                    )
                if result.speaker_b:
                    b = result.speaker_b
                    face_detail += (
                        f"  B(nose={b.nose_tip_x:.0f},{b.nose_tip_y:.0f}"
                        f" eye_y={b.eye_mid_y:.0f})"
                    )

                logger.info(
                    "  [%d/%d] @ %.1fs — %d face(s)%s",
                    idx, num_samples, ts, result.speakers_count, face_detail,
                )

                sample: dict = {"timestamp": ts, "speakers_count": result.speakers_count}
                if result.speaker_a:
                    a = result.speaker_a
                    # Scale coords from BATCH_SCALE_WIDTH px space back to source space
                    sample["speaker_a"] = {
                        "nose_tip_x": a.nose_tip_x * batch_coord_scale,
                        "nose_tip_y": a.nose_tip_y * batch_coord_scale,
                        "eye_mid_x": a.eye_mid_x * batch_coord_scale,
                        "eye_mid_y": a.eye_mid_y * batch_coord_scale,
                        "bbox_center_x": a.bbox_center_x * batch_coord_scale,
                        "bbox_center_y": a.bbox_center_y * batch_coord_scale,
                    }
                if result.speaker_b:
                    b = result.speaker_b
                    # Scale coords from BATCH_SCALE_WIDTH px space back to source space
                    sample["speaker_b"] = {
                        "nose_tip_x": b.nose_tip_x * batch_coord_scale,
                        "nose_tip_y": b.nose_tip_y * batch_coord_scale,
                        "eye_mid_x": b.eye_mid_x * batch_coord_scale,
                        "eye_mid_y": b.eye_mid_y * batch_coord_scale,
                        "bbox_center_x": b.bbox_center_x * batch_coord_scale,
                        "bbox_center_y": b.bbox_center_y * batch_coord_scale,
                    }
                sample["speakers"] = []
                for i, sp in enumerate(result.speakers, start=1):
                    sample["speakers"].append({
                        "speaker_index": i,
                        "nose_tip_x":    sp.nose_tip_x    * batch_coord_scale,
                        "nose_tip_y":    sp.nose_tip_y    * batch_coord_scale,
                        "eye_mid_x":     sp.eye_mid_x     * batch_coord_scale,
                        "eye_mid_y":     sp.eye_mid_y     * batch_coord_scale,
                        "bbox_center_x": sp.bbox_center_x * batch_coord_scale,
                        "bbox_center_y": sp.bbox_center_y * batch_coord_scale,
                    })

                # Validate speaker_b separation from speaker_a
                if "speaker_a" in sample and "speaker_b" in sample and sample["speakers"]:
                    replacement = _validate_speaker_b(
                        sample["speaker_a"]["nose_tip_x"],
                        sample["speaker_b"]["nose_tip_x"],
                        sample["speakers"],
                        source_w,
                    )
                    if replacement is not None:
                        sample["speaker_b"] = dict(replacement)
                    elif abs(sample["speaker_b"]["nose_tip_x"] - sample["speaker_a"]["nose_tip_x"]) < MIN_SPEAKER_SEPARATION_RATIO * source_w:
                        del sample["speaker_b"]
                        sample["speakers_count"] = 1

                samples.append(sample)

            except Exception as e:
                logger.warning("Face detection failed at %.1fs: %s", ts, e)

        # Clean up temp directory
        try:
            shutil.rmtree(tmp_dir, ignore_errors=True)
        except Exception as cleanup_err:
            logger.warning("Could not remove temp frame dir %s: %s", tmp_dir, cleanup_err)

    else:
        # --- Fallback: original per-frame extraction ---
        logger.info("  using per-frame extraction fallback (%d frames)", num_samples)
        for idx, ts in enumerate(sample_times, start=1):
            frame_path = os.path.join(metadata_dir, f"face_sample_{ts:.1f}s.jpg")
            try:
                from backend.config import settings
                logger.info("  [%d/%d] extracting frame @ %.1fs ...", idx, num_samples, ts)
                if settings.PROCESSING_BACKEND == "nca":
                    from backend.nca.nca_operations import nca_extract_thumbnail
                    await nca_extract_thumbnail(video.file_path, frame_path, ts)
                else:
                    from backend.nca.video_operations import VideoOperations
                    await VideoOperations().extract_frame(video.file_path, frame_path, ts)

                result = detect_faces_in_frame(frame_path)

                face_detail = ""
                if result.speaker_a:
                    a = result.speaker_a
                    face_detail += (
                        f"  A(nose={a.nose_tip_x:.0f},{a.nose_tip_y:.0f}"
                        f" eye_y={a.eye_mid_y:.0f})"
                    )
                if result.speaker_b:
                    b = result.speaker_b
                    face_detail += (
                        f"  B(nose={b.nose_tip_x:.0f},{b.nose_tip_y:.0f}"
                        f" eye_y={b.eye_mid_y:.0f})"
                    )

                logger.info(
                    "  [%d/%d] @ %.1fs — %d face(s)%s",
                    idx, num_samples, ts, result.speakers_count, face_detail,
                )

                sample: dict = {"timestamp": ts, "speakers_count": result.speakers_count}
                if result.speaker_a:
                    a = result.speaker_a
                    sample["speaker_a"] = {
                        "nose_tip_x": a.nose_tip_x,
                        "nose_tip_y": a.nose_tip_y,
                        "eye_mid_x": a.eye_mid_x,
                        "eye_mid_y": a.eye_mid_y,
                        "bbox_center_x": a.bbox_center_x,
                        "bbox_center_y": a.bbox_center_y,
                    }
                if result.speaker_b:
                    b = result.speaker_b
                    sample["speaker_b"] = {
                        "nose_tip_x": b.nose_tip_x,
                        "nose_tip_y": b.nose_tip_y,
                        "eye_mid_x": b.eye_mid_x,
                        "eye_mid_y": b.eye_mid_y,
                        "bbox_center_x": b.bbox_center_x,
                        "bbox_center_y": b.bbox_center_y,
                    }
                sample["speakers"] = []
                for i, sp in enumerate(result.speakers, start=1):
                    sample["speakers"].append({
                        "speaker_index": i,
                        "nose_tip_x":    sp.nose_tip_x,
                        "nose_tip_y":    sp.nose_tip_y,
                        "eye_mid_x":     sp.eye_mid_x,
                        "eye_mid_y":     sp.eye_mid_y,
                        "bbox_center_x": sp.bbox_center_x,
                        "bbox_center_y": sp.bbox_center_y,
                    })

                # Validate speaker_b separation from speaker_a
                if "speaker_a" in sample and "speaker_b" in sample and sample["speakers"]:
                    replacement = _validate_speaker_b(
                        sample["speaker_a"]["nose_tip_x"],
                        sample["speaker_b"]["nose_tip_x"],
                        sample["speakers"],
                        source_w,
                    )
                    if replacement is not None:
                        sample["speaker_b"] = dict(replacement)
                    elif abs(sample["speaker_b"]["nose_tip_x"] - sample["speaker_a"]["nose_tip_x"]) < MIN_SPEAKER_SEPARATION_RATIO * source_w:
                        del sample["speaker_b"]
                        sample["speakers_count"] = 1

                samples.append(sample)

            except Exception as e:
                logger.warning("Face detection failed at %.1fs: %s", ts, e)
            finally:
                try:
                    os.remove(frame_path)
                except OSError:
                    pass

    is_multi = bool(video.is_multi_speaker)
    summary = _build_summary(samples, is_multi_speaker=is_multi)
    segments = _build_segments(samples, source_w, duration, is_multi_speaker=is_multi)
    face_data = {"samples": samples, "summary": summary, "segments": segments}

    # Compute tile bounds for N-speaker grid layout (3+ speakers)
    if is_multi and summary.get("speakers"):
        from backend.utils.grid_inference import infer_grid_and_tile_bounds
        source_h = video.height or 1080
        tile_bounds_list = infer_grid_and_tile_bounds(summary["speakers"], source_w, source_h)
        if tile_bounds_list:
            face_data["tile_bounds"] = [
                {
                    "speaker_index": tb.speaker_index,
                    "tile_x": tb.tile_x,
                    "tile_y": tb.tile_y,
                    "tile_w": tb.tile_w,
                    "tile_h": tb.tile_h,
                }
                for tb in tile_bounds_list
            ]
            logger.info("Grid inference: %d tiles computed for %d speakers",
                        len(tile_bounds_list), len(summary["speakers"]))

    face_data_path = os.path.join(metadata_dir, f"{video.id}_faces.json")
    with open(face_data_path, "w") as f:
        json.dump(face_data, f, indent=2)

    logger.info(
        "DETECT_FACES complete — %d/%d samples succeeded, %d segment(s), speakers=%d | %s",
        len(samples), num_samples, len(segments), summary.get("speakers_count", 0),
        face_data_path,
    )


def _median(values: list) -> float:
    if not values:
        return 0.0
    return statistics.median(values)


def _build_summary(samples: list, is_multi_speaker: bool = False) -> dict:
    """Median-aggregate speaker positions across all sample frames."""
    if not samples:
        return {"speakers_count": 0}

    counts = [s["speakers_count"] for s in samples]
    speakers_count = round(_median(counts))

    a_nose_xs = [s["speaker_a"]["nose_tip_x"] for s in samples if "speaker_a" in s]
    a_eye_ys = [s["speaker_a"]["eye_mid_y"] for s in samples if "speaker_a" in s]
    b_nose_xs = [s["speaker_b"]["nose_tip_x"] for s in samples if "speaker_b" in s]
    b_eye_ys = [s["speaker_b"]["eye_mid_y"] for s in samples if "speaker_b" in s]

    # Filter outlier speaker_b values that are left of speaker_a median
    if b_nose_xs and a_nose_xs:
        a_med = _median(a_nose_xs)
        filtered_b = [x for x in b_nose_xs if x > a_med]
        if filtered_b:
            b_nose_xs = filtered_b
            b_eye_ys = [
                s["speaker_b"]["eye_mid_y"]
                for s in samples
                if "speaker_b" in s and s["speaker_b"]["nose_tip_x"] > a_med
            ]

    summary: dict = {"speakers_count": speakers_count}

    if a_nose_xs:
        summary["speaker_a_nose_x"] = _median(a_nose_xs)
        summary["speaker_a_eye_y"] = _median(a_eye_ys) if a_eye_ys else None

    if b_nose_xs:
        summary["speaker_b_nose_x"] = _median(b_nose_xs)
        summary["speaker_b_eye_y"] = _median(b_eye_ys) if b_eye_ys else None

    # Midpoint between both speakers (for full_frame / vertical / square)
    if a_nose_xs and b_nose_xs:
        summary["midpoint_x"] = (_median(a_nose_xs) + _median(b_nose_xs)) / 2
        mid_eye_vals = (a_eye_ys or []) + (b_eye_ys or [])
        summary["midpoint_eye_y"] = _median(mid_eye_vals) if mid_eye_vals else None
    elif a_nose_xs:
        summary["midpoint_x"] = _median(a_nose_xs)
        summary["midpoint_eye_y"] = _median(a_eye_ys) if a_eye_ys else None

    # N-speaker mode: build per-speaker median coords from the speakers list
    if is_multi_speaker:
        summary["speakers"] = _build_per_speaker_summary(samples, speakers_count)

    return summary


def _build_per_speaker_summary(samples: list, speakers_count: int) -> list:
    """
    Build per-speaker median coordinates from the 'speakers' list in each sample.
    Returns a list of dicts: [{"index": 1, "nose_x": ..., "eye_y": ...}, ...]
    """
    # Collect coords per speaker_index
    per_speaker: dict = {}  # index -> {"nose_xs": [], "eye_ys": []}
    for s in samples:
        for sp in s.get("speakers", []):
            idx = sp.get("speaker_index")
            if idx is None:
                continue
            if idx not in per_speaker:
                per_speaker[idx] = {"nose_xs": [], "nose_ys": [], "eye_ys": []}
            per_speaker[idx]["nose_xs"].append(sp["nose_tip_x"])
            per_speaker[idx]["nose_ys"].append(sp["nose_tip_y"])
            if sp.get("eye_mid_y"):
                per_speaker[idx]["eye_ys"].append(sp["eye_mid_y"])

    # Only include speakers that appear in at least 30% of samples
    min_appearances = max(1, int(len(samples) * 0.30))
    result = []
    for idx in sorted(per_speaker.keys()):
        data = per_speaker[idx]
        if len(data["nose_xs"]) < min_appearances:
            continue
        result.append({
            "index": idx,
            "nose_x": _median(data["nose_xs"]),
            "nose_y": _median(data["nose_ys"]),
            "eye_y": _median(data["eye_ys"]) if data["eye_ys"] else None,
        })

    return result


def _build_segments(samples: list, source_w: float, video_duration: float = None, is_multi_speaker: bool = False) -> list:
    """
    Group samples into contiguous segments based on face position stability.

    Returns a list of segment dicts with source-relative start/end times:
      {start_time, end_time, face_x, eye_mid_y, speakers_count, speaker_type}
    """
    if not samples:
        return []

    # Step 1: compute active_face_x and speaker_type per sample
    annotated = []
    for s in samples:
        count = s.get("speakers_count", 0)
        sp_a = s.get("speaker_a")
        sp_b = s.get("speaker_b")

        if count >= 2 and sp_a and sp_b:
            face_x = (sp_a["nose_tip_x"] + sp_b["nose_tip_x"]) / 2
            eye_mid_y = (
                ((sp_a.get("eye_mid_y") or 0) + (sp_b.get("eye_mid_y") or 0)) / 2
                if sp_a.get("eye_mid_y") and sp_b.get("eye_mid_y")
                else sp_a.get("eye_mid_y") or sp_b.get("eye_mid_y")
            )
            speaker_type = "both"
        elif count >= 1 and (sp_a or sp_b):
            sp = sp_a or sp_b
            face_x = sp["nose_tip_x"]
            eye_mid_y = sp.get("eye_mid_y")
            speaker_type = "a" if face_x <= source_w / 2 else "b"
        else:
            face_x = None
            eye_mid_y = None
            speaker_type = "none"

        annotated.append({
            "timestamp": s["timestamp"],
            "face_x": face_x,
            "eye_mid_y": eye_mid_y,
            "speaker_type": speaker_type,
            "speakers_count": count,
            "sp_a": sp_a,
            "sp_b": sp_b,
            "speakers": s.get("speakers", []),  # carry full list for N-speaker mode
        })

    # Step 2: median-smooth face_x over SMOOTH_WINDOW sliding window
    smoothed_xs = []
    half = SMOOTH_WINDOW // 2
    for i, a in enumerate(annotated):
        if a["face_x"] is None:
            smoothed_xs.append(None)
        else:
            window_vals = [
                annotated[j]["face_x"]
                for j in range(max(0, i - half), min(len(annotated), i + half + 1))
                if annotated[j]["face_x"] is not None
            ]
            smoothed_xs.append(statistics.median(window_vals) if window_vals else None)

    # Step 3: detect segment boundaries (indices where a new segment starts)
    seg_starts = [0]
    for i in range(1, len(annotated)):
        prev_x = smoothed_xs[i - 1]
        curr_x = smoothed_xs[i]
        # Transition to/from None face detection
        if (prev_x is None) != (curr_x is None):
            seg_starts.append(i)
        elif prev_x is not None and curr_x is not None:
            if abs(curr_x - prev_x) > JUMP_THRESHOLD_RATIO * source_w:
                seg_starts.append(i)
    seg_starts.append(len(annotated))  # sentinel

    # Step 4: aggregate each segment into a dict
    segments = []
    for k in range(len(seg_starts) - 1):
        s_idx = seg_starts[k]
        e_idx = seg_starts[k + 1]
        seg_samples = annotated[s_idx:e_idx]
        if not seg_samples:
            continue

        seg_start_time = seg_samples[0]["timestamp"]
        # end_time = first timestamp of the next segment, or video_duration for the last
        if k < len(seg_starts) - 2:
            seg_end_time = annotated[seg_starts[k + 1]]["timestamp"]
        else:
            seg_end_time = video_duration if video_duration is not None else seg_samples[-1]["timestamp"]

        face_xs = [s["face_x"] for s in seg_samples if s["face_x"] is not None]
        eye_ys = [s["eye_mid_y"] for s in seg_samples if s["eye_mid_y"] is not None]
        counts = [s["speakers_count"] for s in seg_samples]
        types = [s["speaker_type"] for s in seg_samples]

        face_x = statistics.median(face_xs) if face_xs else None
        eye_mid_y = statistics.median(eye_ys) if eye_ys else None
        speakers_count = round(statistics.median(counts)) if counts else 0

        # mode of speaker_type; prefer "both" on tie
        type_counts: dict = {}
        for t in types:
            type_counts[t] = type_counts.get(t, 0) + 1
        max_count = max(type_counts.values())
        top_types = [t for t, c in type_counts.items() if c == max_count]
        speaker_type = "both" if "both" in top_types else top_types[0]

        seg_dict = {
            "start_time": seg_start_time,
            "end_time": seg_end_time,
            "face_x": face_x,
            "eye_mid_y": eye_mid_y,
            "speakers_count": speakers_count,
            "speaker_type": speaker_type,
        }

        # Median-aggregate per-speaker coords over all samples in the segment
        a_xs = [s["sp_a"]["nose_tip_x"] for s in seg_samples if s.get("sp_a")]
        b_xs = [s["sp_b"]["nose_tip_x"] for s in seg_samples if s.get("sp_b")]
        a_eys = [s["sp_a"].get("eye_mid_y") for s in seg_samples if s.get("sp_a") and s["sp_a"].get("eye_mid_y")]
        b_eys = [s["sp_b"].get("eye_mid_y") for s in seg_samples if s.get("sp_b") and s["sp_b"].get("eye_mid_y")]

        if speaker_type == "both":
            if a_xs:
                seg_dict["face_a_x"] = statistics.median(a_xs)
                seg_dict["eye_a_y"] = statistics.median(a_eys) if a_eys else None
            if b_xs:
                seg_dict["face_b_x"] = statistics.median(b_xs)
                seg_dict["eye_b_y"] = statistics.median(b_eys) if b_eys else None
        elif speaker_type == "a" and a_xs:
            seg_dict["face_a_x"] = statistics.median(a_xs)
            seg_dict["eye_a_y"] = statistics.median(a_eys) if a_eys else None
        elif speaker_type == "b" and b_xs:
            seg_dict["face_b_x"] = statistics.median(b_xs)
            seg_dict["eye_b_y"] = statistics.median(b_eys) if b_eys else None

        # N-speaker mode: per-speaker coords within this segment
        if is_multi_speaker:
            seg_dict["speakers"] = _build_per_speaker_segment(seg_samples)

        segments.append(seg_dict)

    return segments


def _build_per_speaker_segment(seg_samples: list) -> list:
    """
    Median-aggregate per-speaker coordinates across all samples in one segment.
    Uses the full 'speakers' list carried in each annotated sample.
    """
    per_speaker: dict = {}  # index -> {nose_xs, nose_ys, eye_ys}
    for a in seg_samples:
        for sp in a.get("speakers", []):
            idx = sp.get("speaker_index")
            if idx is None:
                continue
            if idx not in per_speaker:
                per_speaker[idx] = {"nose_xs": [], "nose_ys": [], "eye_ys": []}
            per_speaker[idx]["nose_xs"].append(sp["nose_tip_x"])
            per_speaker[idx]["nose_ys"].append(sp["nose_tip_y"])
            if sp.get("eye_mid_y"):
                per_speaker[idx]["eye_ys"].append(sp["eye_mid_y"])

    result = []
    for idx in sorted(per_speaker.keys()):
        data = per_speaker[idx]
        if not data["nose_xs"]:
            continue
        result.append({
            "index": idx,
            "nose_x": statistics.median(data["nose_xs"]),
            "nose_y": statistics.median(data["nose_ys"]),
            "eye_y": statistics.median(data["eye_ys"]) if data["eye_ys"] else None,
        })
    return result
