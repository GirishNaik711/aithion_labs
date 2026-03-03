"""
Face Detection & Segment Analysis — Standalone Test Script
===========================================================
Runs the exact same sampling + segment-building logic as the DETECT_FACES
workflow stage, but against any video file you provide.

Usage:
    python scripts/test_face_segments/detect.py <video_path> [options]

Options:
    --interval SECS     Sample interval in seconds (default: 2.0)
    --max-samples N     Max number of samples (default: 60)
    --out-dir DIR       Where to save face_data.json and sample frames
                        (default: ./face_test_output/<video_name>/)
    --save-frames       Save extracted frame JPEGs (lets you visually verify)
    --no-visualize      Skip ASCII timeline printout

Examples:
    python scripts/test_face_segments/detect.py myvideo.mp4
    python scripts/test_face_segments/detect.py myvideo.mp4 --interval 1.0 --save-frames
    python scripts/test_face_segments/detect.py myvideo.mp4 --out-dir ./output
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

# ── Resolve repo root so we can import backend modules ──────────────────────
_SCRIPT_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _SCRIPT_DIR.parent.parent
sys.path.insert(0, str(_REPO_ROOT))

from backend.utils.face_detector import detect_faces_in_frame

# ── Constants (mirror detect_faces.py) ──────────────────────────────────────
SAMPLE_INTERVAL_SECONDS = 2.0
MAX_SAMPLES = 60
JUMP_THRESHOLD_RATIO = 0.20
SMOOTH_WINDOW = 3
BATCH_SCALE_WIDTH = 640
MIN_SPEAKER_SEPARATION_RATIO = 0.20  # speaker_b must be ≥20% of frame width from speaker_a


def _validate_speaker_b(speaker_a_x, speaker_b_x, speakers_list, frame_width):
    """
    Check speaker_b has sufficient separation from speaker_a.
    Returns a replacement speaker dict, or None.
    """
    min_sep = MIN_SPEAKER_SEPARATION_RATIO * frame_width
    if abs(speaker_b_x - speaker_a_x) >= min_sep:
        return None
    best = None
    for sp in speakers_list:
        if abs(sp["nose_tip_x"] - speaker_a_x) >= min_sep:
            if best is None or sp["nose_tip_x"] > best["nose_tip_x"]:
                best = sp
    return best


# ── FFmpeg helpers ───────────────────────────────────────────────────────────

def _ffprobe_duration_and_size(video_path: str) -> tuple[float, int, int]:
    """Return (duration_secs, width_px, height_px) via ffprobe."""
    result = subprocess.run(
        [
            "ffprobe", "-v", "quiet",
            "-print_format", "json",
            "-show_format", "-show_streams",
            video_path,
        ],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    if result.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {result.stderr.decode()[-500:]}")

    data = json.loads(result.stdout)
    duration = float(data.get("format", {}).get("duration", 0))
    w, h = 1920, 1080
    for stream in data.get("streams", []):
        if stream.get("codec_type") == "video":
            w = stream.get("width", 1920)
            h = stream.get("height", 1080)
            break
    return duration, w, h


def _extract_frame_ffmpeg(video_path: str, output_path: str, timestamp: float, scale_w: int = None):
    """Extract a single frame at `timestamp` seconds using ffmpeg."""
    vf = f"scale={scale_w}:-2" if scale_w else "scale=iw:ih"
    result = subprocess.run(
        [
            "ffmpeg", "-y",
            "-ss", str(timestamp),
            "-i", video_path,
            "-frames:v", "1",
            "-vf", vf,
            "-q:v", "2",
            output_path,
        ],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg extract_frame failed at {timestamp}s: {result.stderr.decode()[-300:]}")


# ── Core logic (mirrors detect_faces.py) ────────────────────────────────────

def _median(values: list) -> float:
    return statistics.median(values) if values else 0.0


def _build_summary(samples: list) -> dict:
    if not samples:
        return {"speakers_count": 0}

    counts = [s["speakers_count"] for s in samples]
    speakers_count = round(_median(counts))

    a_nose_xs = [s["speaker_a"]["nose_tip_x"] for s in samples if "speaker_a" in s]
    a_eye_ys  = [s["speaker_a"]["eye_mid_y"]  for s in samples if "speaker_a" in s]
    b_nose_xs = [s["speaker_b"]["nose_tip_x"] for s in samples if "speaker_b" in s]
    b_eye_ys  = [s["speaker_b"]["eye_mid_y"]  for s in samples if "speaker_b" in s]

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
        summary["speaker_a_eye_y"]  = _median(a_eye_ys) if a_eye_ys else None
    if b_nose_xs:
        summary["speaker_b_nose_x"] = _median(b_nose_xs)
        summary["speaker_b_eye_y"]  = _median(b_eye_ys) if b_eye_ys else None
    if a_nose_xs and b_nose_xs:
        summary["midpoint_x"] = (_median(a_nose_xs) + _median(b_nose_xs)) / 2
        mid_eye = (a_eye_ys or []) + (b_eye_ys or [])
        summary["midpoint_eye_y"] = _median(mid_eye) if mid_eye else None
    elif a_nose_xs:
        summary["midpoint_x"]     = _median(a_nose_xs)
        summary["midpoint_eye_y"] = _median(a_eye_ys) if a_eye_ys else None

    return summary


def _build_segments(samples: list, source_w: float, video_duration: float = None) -> list:
    if not samples:
        return []

    annotated = []
    for s in samples:
        count = s.get("speakers_count", 0)
        sp_a  = s.get("speaker_a")
        sp_b  = s.get("speaker_b")

        if count >= 2 and sp_a and sp_b:
            face_x     = (sp_a["nose_tip_x"] + sp_b["nose_tip_x"]) / 2
            eye_mid_y  = (
                ((sp_a.get("eye_mid_y") or 0) + (sp_b.get("eye_mid_y") or 0)) / 2
                if sp_a.get("eye_mid_y") and sp_b.get("eye_mid_y")
                else sp_a.get("eye_mid_y") or sp_b.get("eye_mid_y")
            )
            speaker_type = "both"
        elif count >= 1 and (sp_a or sp_b):
            sp          = sp_a or sp_b
            face_x      = sp["nose_tip_x"]
            eye_mid_y   = sp.get("eye_mid_y")
            speaker_type = "a" if face_x <= source_w / 2 else "b"
        else:
            face_x = eye_mid_y = None
            speaker_type = "none"

        annotated.append({
            "timestamp":     s["timestamp"],
            "face_x":        face_x,
            "eye_mid_y":     eye_mid_y,
            "speaker_type":  speaker_type,
            "speakers_count": count,
            "sp_a":          sp_a,
            "sp_b":          sp_b,
        })

    # Median-smooth face_x
    half = SMOOTH_WINDOW // 2
    smoothed_xs = []
    for i, a in enumerate(annotated):
        if a["face_x"] is None:
            smoothed_xs.append(None)
        else:
            window = [
                annotated[j]["face_x"]
                for j in range(max(0, i - half), min(len(annotated), i + half + 1))
                if annotated[j]["face_x"] is not None
            ]
            smoothed_xs.append(statistics.median(window) if window else None)

    # Detect segment boundaries
    seg_starts = [0]
    for i in range(1, len(annotated)):
        prev_x = smoothed_xs[i - 1]
        curr_x = smoothed_xs[i]
        if (prev_x is None) != (curr_x is None):
            seg_starts.append(i)
        elif prev_x is not None and curr_x is not None:
            if abs(curr_x - prev_x) > JUMP_THRESHOLD_RATIO * source_w:
                seg_starts.append(i)
    seg_starts.append(len(annotated))

    segments = []
    for k in range(len(seg_starts) - 1):
        s_idx = seg_starts[k]
        e_idx = seg_starts[k + 1]
        seg_samples = annotated[s_idx:e_idx]
        if not seg_samples:
            continue

        seg_start_time = seg_samples[0]["timestamp"]
        seg_end_time = (
            annotated[seg_starts[k + 1]]["timestamp"]
            if k < len(seg_starts) - 2
            else (video_duration if video_duration is not None else seg_samples[-1]["timestamp"])
        )

        face_xs  = [s["face_x"]    for s in seg_samples if s["face_x"]    is not None]
        eye_ys   = [s["eye_mid_y"] for s in seg_samples if s["eye_mid_y"] is not None]
        counts   = [s["speakers_count"] for s in seg_samples]
        types    = [s["speaker_type"]   for s in seg_samples]

        face_x      = statistics.median(face_xs) if face_xs else None
        eye_mid_y   = statistics.median(eye_ys)  if eye_ys  else None
        spk_count   = round(statistics.median(counts)) if counts else 0

        type_counts: dict = {}
        for t in types:
            type_counts[t] = type_counts.get(t, 0) + 1
        max_c = max(type_counts.values())
        top   = [t for t, c in type_counts.items() if c == max_c]
        speaker_type = "both" if "both" in top else top[0]

        seg_dict = {
            "start_time":    seg_start_time,
            "end_time":      seg_end_time,
            "face_x":        face_x,
            "eye_mid_y":     eye_mid_y,
            "speakers_count": spk_count,
            "speaker_type":  speaker_type,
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

        segments.append(seg_dict)

    return segments


# ── Visualisation ────────────────────────────────────────────────────────────

_TYPE_ICONS = {"both": "👥", "a": "🅰 ", "b": "🅱 ", "none": "✕ "}
_TYPE_BARS  = {"both": "═", "a": "─", "b": "╌", "none": " "}


def _print_timeline(samples: list, segments: list, source_w: int, duration: float):
    print("\n" + "─" * 70)
    print("  SAMPLE TABLE")
    print("─" * 70)
    print(f"  {'Time':>6}  {'Faces':>5}  {'Type':>6}  {'face_x':>8}  {'eye_y':>8}")
    print("  " + "─" * 50)
    for s in samples:
        count = s["speakers_count"]
        sp_a  = s.get("speaker_a")
        sp_b  = s.get("speaker_b")
        if count >= 2 and sp_a and sp_b:
            face_x    = (sp_a["nose_tip_x"] + sp_b["nose_tip_x"]) / 2
            sp_type   = "both"
        elif sp_a or sp_b:
            sp        = sp_a or sp_b
            face_x    = sp["nose_tip_x"]
            sp_type   = "a" if face_x <= source_w / 2 else "b"
        else:
            face_x  = None
            sp_type = "none"

        eye_y_str  = f"{(sp_a or sp_b or {}).get('eye_mid_y', 0):.0f}" if (sp_a or sp_b) else "—"
        face_x_str = f"{face_x:.0f}" if face_x is not None else "—"
        print(f"  {s['timestamp']:>6.1f}s  {count:>5}  {sp_type:>6}  {face_x_str:>8}  {eye_y_str:>8}")

    print("\n" + "─" * 70)
    print(f"  SEGMENTS  ({len(segments)} detected)")
    print("─" * 70)
    for i, seg in enumerate(segments):
        icon = _TYPE_ICONS.get(seg["speaker_type"], "?")
        face_x_str = f"{seg['face_x']:.0f}" if seg["face_x"] is not None else "none"
        eye_y_str  = f"{seg['eye_mid_y']:.0f}" if seg.get("eye_mid_y") else "—"
        print(
            f"  Seg {i+1:>2}  {icon} {seg['speaker_type']:>4}"
            f"  {seg['start_time']:.2f}s → {seg['end_time']:.2f}s"
            f"  ({seg['end_time'] - seg['start_time']:.2f}s)"
            f"  face_x={face_x_str}  eye_y={eye_y_str}"
            f"  faces={seg['speakers_count']}"
        )

    # ASCII timeline bar
    if duration > 0 and segments:
        bar_width = 60
        bar = [" "] * bar_width
        for seg in segments:
            start_frac = seg["start_time"] / duration
            end_frac   = min(seg["end_time"] / duration, 1.0)
            s_pos = int(start_frac * bar_width)
            e_pos = int(end_frac   * bar_width)
            char  = _TYPE_BARS.get(seg["speaker_type"], "?")
            for j in range(s_pos, min(e_pos, bar_width)):
                bar[j] = char
        print("\n  Timeline:")
        print("  |" + "".join(bar) + "|")
        print("  0s" + " " * (bar_width - 4) + f"{duration:.0f}s")
        print("  ─ speaker_a   ╌ speaker_b   ═ both   blank = no face")
    print("─" * 70)


# ── Main ─────────────────────────────────────────────────────────────────────

async def run(args):
    video_path = os.path.abspath(args.video)
    if not os.path.exists(video_path):
        print(f"ERROR: File not found: {video_path}", file=sys.stderr)
        sys.exit(1)

    video_name = Path(video_path).stem
    out_dir = os.path.abspath(args.out_dir or f"face_test_output/{video_name}")
    os.makedirs(out_dir, exist_ok=True)

    print(f"Video   : {video_path}")
    print(f"Output  : {out_dir}")

    # 1. Probe video
    print("\n[1/3] Probing video with ffprobe...")
    duration, source_w, source_h = _ffprobe_duration_and_size(video_path)
    print(f"       Duration={duration:.2f}s  Size={source_w}x{source_h}")

    interval = args.interval
    max_s    = args.max_samples
    num_samples = max(4, min(max_s, int(math.floor(duration / interval))))
    eff_interval = duration / num_samples
    sample_times = [min(eff_interval * i, duration - 0.1) for i in range(num_samples)]
    coord_scale  = source_w / BATCH_SCALE_WIDTH

    print(f"       Samples={num_samples}  interval={eff_interval:.2f}s")

    # 2. Extract frames and run detection
    print(f"\n[2/3] Running face detection on {num_samples} frames...")
    samples = []
    with tempfile.TemporaryDirectory() as tmp_dir:
        for idx, ts in enumerate(sample_times, start=1):
            frame_path = os.path.join(tmp_dir, f"frame_{ts:.2f}s.jpg")
            try:
                _extract_frame_ffmpeg(video_path, frame_path, ts, scale_w=BATCH_SCALE_WIDTH)
                result = detect_faces_in_frame(frame_path)

                sample: dict = {"timestamp": ts, "speakers_count": result.speakers_count}
                if result.speaker_a:
                    a = result.speaker_a
                    sample["speaker_a"] = {
                        "nose_tip_x":    a.nose_tip_x    * coord_scale,
                        "nose_tip_y":    a.nose_tip_y    * coord_scale,
                        "eye_mid_x":     a.eye_mid_x     * coord_scale,
                        "eye_mid_y":     a.eye_mid_y     * coord_scale,
                        "bbox_center_x": a.bbox_center_x * coord_scale,
                        "bbox_center_y": a.bbox_center_y * coord_scale,
                    }
                if result.speaker_b:
                    b = result.speaker_b
                    sample["speaker_b"] = {
                        "nose_tip_x":    b.nose_tip_x    * coord_scale,
                        "nose_tip_y":    b.nose_tip_y    * coord_scale,
                        "eye_mid_x":     b.eye_mid_x     * coord_scale,
                        "eye_mid_y":     b.eye_mid_y     * coord_scale,
                        "bbox_center_x": b.bbox_center_x * coord_scale,
                        "bbox_center_y": b.bbox_center_y * coord_scale,
                    }
                sample["speakers"] = []
                for i, sp in enumerate(result.speakers, start=1):
                    sample["speakers"].append({
                        "speaker_index": i,
                        "nose_tip_x":    sp.nose_tip_x    * coord_scale,
                        "nose_tip_y":    sp.nose_tip_y    * coord_scale,
                        "eye_mid_x":     sp.eye_mid_x     * coord_scale,
                        "eye_mid_y":     sp.eye_mid_y     * coord_scale,
                        "bbox_center_x": sp.bbox_center_x * coord_scale,
                        "bbox_center_y": sp.bbox_center_y * coord_scale,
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

                status = f"{result.speakers_count} face(s)"
                if result.speaker_a:
                    status += f"  A@({result.speaker_a.nose_tip_x * coord_scale:.0f},{result.speaker_a.nose_tip_y * coord_scale:.0f})"
                if result.speaker_b:
                    status += f"  B@({result.speaker_b.nose_tip_x * coord_scale:.0f},{result.speaker_b.nose_tip_y * coord_scale:.0f})"
                print(f"  [{idx:>3}/{num_samples}] @ {ts:>6.1f}s  {status}")

                # Optionally copy frame to output dir
                if args.save_frames:
                    import shutil
                    saved = os.path.join(out_dir, f"frame_{ts:.2f}s.jpg")
                    shutil.copy2(frame_path, saved)

            except Exception as e:
                print(f"  [{idx:>3}/{num_samples}] @ {ts:>6.1f}s  FAILED: {e}")

    # 3. Build summary + segments
    print("\n[3/3] Building summary and segments...")
    summary  = _build_summary(samples)
    segments = _build_segments(samples, source_w, duration)

    face_data = {"samples": samples, "summary": summary, "segments": segments}

    # Grid inference for N-speaker tile bounds
    speakers = summary.get("speakers", [])
    if not speakers and summary.get("speakers_count", 0) >= 3:
        # Build a minimal speakers list from samples for grid inference
        pass
    if speakers and len(speakers) >= 3:
        from backend.utils.grid_inference import infer_grid_and_tile_bounds
        tile_bounds_list = infer_grid_and_tile_bounds(speakers, source_w, source_h)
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
            print(f"       Grid inference: {len(tile_bounds_list)} tiles for {len(speakers)} speakers")

    out_json  = os.path.join(out_dir, "face_data.json")
    with open(out_json, "w") as f:
        json.dump(face_data, f, indent=2)

    print(f"       Saved face_data.json → {out_json}")
    print(f"       Summary: {summary}")
    print(f"       Segments detected: {len(segments)}")

    if not args.no_visualize:
        _print_timeline(samples, segments, source_w, duration)

    print(f"\nDone. face_data.json saved to:\n  {out_json}")
    if args.save_frames:
        print(f"  Frames saved to:  {out_dir}/")


def main():
    parser = argparse.ArgumentParser(
        description="Test face detection & segment analysis on any video file",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("video",         help="Path to input video file")
    parser.add_argument("--interval",    type=float, default=SAMPLE_INTERVAL_SECONDS,
                        help=f"Sample interval in seconds (default: {SAMPLE_INTERVAL_SECONDS})")
    parser.add_argument("--max-samples", type=int,   default=MAX_SAMPLES,
                        help=f"Max number of samples (default: {MAX_SAMPLES})")
    parser.add_argument("--out-dir",     default=None,
                        help="Output directory (default: ./face_test_output/<video_name>/)")
    parser.add_argument("--save-frames", action="store_true",
                        help="Save extracted frame JPEGs to output dir")
    parser.add_argument("--no-visualize", action="store_true",
                        help="Skip ASCII timeline printout")
    args = parser.parse_args()
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
