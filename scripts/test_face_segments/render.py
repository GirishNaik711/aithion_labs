"""
Segmented Variant Renderer — Standalone Test Script
=====================================================
Renders one or more crop variants from a video + face_data.json produced
by detect.py.  Uses the exact same segmented-rendering logic as the
RENDER_VARIANTS workflow stage.

Usage:
    python scripts/test_face_segments/render.py <video_path> <face_data_json> [options]

Options:
    --variant TYPE      Variant(s) to render: vertical, square, speaker_a,
                        speaker_b, square_a, square_b, full_frame
                        Can be passed multiple times. Default: vertical square
    --clip-start SECS   Clip start time within the video (default: 0.0)
    --clip-end SECS     Clip end time within the video (default: full video)
    --out-dir DIR       Output directory (default: ./face_test_output/render/)

Examples:
    # Render default vertical + square for the full video
    python scripts/test_face_segments/render.py myvideo.mp4 face_data.json

    # Render a 10-30s clip, all vertical variants
    python scripts/test_face_segments/render.py myvideo.mp4 face_data.json \\
        --clip-start 10 --clip-end 30 --variant vertical --variant square

    # Render speaker isolations
    python scripts/test_face_segments/render.py myvideo.mp4 face_data.json \\
        --variant speaker_a --variant speaker_b

    # Render from detect.py output directory
    python scripts/test_face_segments/render.py myvideo.mp4 \\
        face_test_output/myvideo/face_data.json --clip-start 5 --clip-end 20
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Optional

# ── Resolve repo root ────────────────────────────────────────────────────────
_SCRIPT_DIR = Path(__file__).resolve().parent
_REPO_ROOT   = _SCRIPT_DIR.parent.parent
sys.path.insert(0, str(_REPO_ROOT))

from backend.utils.crop_calculator import calculate_crop, VARIANT_SPECS, get_speaker_variant_specs

# ── FFmpeg helpers ───────────────────────────────────────────────────────────

def _ffprobe_video_size(video_path: str) -> tuple[float, int, int]:
    result = subprocess.run(
        ["ffprobe", "-v", "quiet", "-print_format", "json",
         "-show_format", "-show_streams", video_path],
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


async def _ffmpeg(*args: str):
    """Run ffmpeg with the given arguments, raising on failure."""
    cmd = ["ffmpeg", "-y"] + list(args)
    print(f"  $ {' '.join(cmd)}")
    result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {result.stderr.decode()[-500:]}")


async def _cut_segment(video_path: str, out_path: str, start: float, end: float):
    duration = end - start
    await _ffmpeg(
        "-ss", str(start), "-i", video_path,
        "-t", str(duration),
        "-c", "copy", "-avoid_negative_ts", "make_zero",
        out_path,
    )


async def _crop_and_scale(
    input_path: str, out_path: str,
    crop_x: int, crop_y: int, crop_w: int, crop_h: int,
    out_w: int, out_h: int,
    start: float = None, duration: float = None,
):
    cmd = []
    if start is not None:
        cmd += ["-ss", str(start)]
    cmd += ["-i", input_path]
    if duration is not None:
        cmd += ["-t", str(duration)]
    vf = f"crop={crop_w}:{crop_h}:{crop_x}:{crop_y},scale={out_w}:{out_h}"
    cmd += ["-vf", vf, "-c:a", "copy", out_path]
    await _ffmpeg(*cmd)


async def _concatenate(parts: list[str], out_path: str):
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as f:
        for p in parts:
            f.write(f"file '{p}'\n")
        list_path = f.name
    try:
        await _ffmpeg(
            "-f", "concat", "-safe", "0",
            "-i", list_path,
            "-c", "copy",
            out_path,
        )
    finally:
        os.unlink(list_path)


# ── Segment helpers (mirror render_variants.py) ──────────────────────────────

def _get_overlapping_segments(segments: list, clip_start: float, clip_end: float) -> list:
    clip_duration = clip_end - clip_start
    result = []
    for seg in segments:
        if seg["end_time"] <= clip_start or seg["start_time"] >= clip_end:
            continue
        clip_seg_start = max(0.0, seg["start_time"] - clip_start)
        clip_seg_end   = min(clip_duration, seg["end_time"]   - clip_start)
        if clip_seg_end <= clip_seg_start:
            continue
        r = dict(seg)
        r["clip_seg_start"] = clip_seg_start
        r["clip_seg_end"]   = clip_seg_end
        result.append(r)
    return result


def _get_face_coords_from_segment(seg: dict, variant_type: str, source_w: float):
    """Return (face_x, eye_mid_y) for a segment, matching render_variants logic."""
    speaker_type = seg.get("speaker_type", "none")
    eye_mid_y    = seg.get("eye_mid_y")

    if variant_type in ("square", "vertical"):
        face_x = seg.get("face_x") or source_w / 2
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

    face_x = seg.get("face_x") or source_w / 2
    return face_x, eye_mid_y


def _get_static_face_center(face_data: dict, clip_start: float, clip_end: float,
                             variant_type: str, source_w: float, source_h: float):
    """Compute a single static face center for the whole clip (non-segmented variants)."""
    summary = face_data.get("summary", {})

    if variant_type in ("speaker_a", "square_a"):
        face_x    = summary.get("speaker_a_nose_x", source_w * 0.25)
        eye_mid_y = summary.get("speaker_a_eye_y")
        return face_x, source_h / 2, eye_mid_y

    if variant_type in ("speaker_b", "square_b"):
        face_x    = summary.get("speaker_b_nose_x", source_w * 0.75)
        eye_mid_y = summary.get("speaker_b_eye_y")
        a_x = summary.get("speaker_a_nose_x")
        if a_x is not None and abs(face_x - a_x) < source_w * 0.15:
            print(f"  WARNING: speaker_b_nose_x ({face_x:.0f}) too close to speaker_a ({a_x:.0f}), using right-quarter fallback")
            return source_w * 0.75, source_h / 2, eye_mid_y
        return face_x, source_h / 2, eye_mid_y

    # vertical / square / full_frame → use midpoint
    face_x    = summary.get("midpoint_x", source_w / 2)
    eye_mid_y = summary.get("midpoint_eye_y")

    # Fall back to closest sample
    if face_x is None:
        mid_time = (clip_start + clip_end) / 2
        samples  = face_data.get("samples", [])
        closest  = min(samples, key=lambda s: abs(s["timestamp"] - mid_time), default=None)
        if closest:
            sp_a = closest.get("speaker_a")
            sp_b = closest.get("speaker_b")
            if sp_a and sp_b:
                face_x = (sp_a["nose_tip_x"] + sp_b["nose_tip_x"]) / 2
            elif sp_a:
                face_x = sp_a["nose_tip_x"]
            elif sp_b:
                face_x = sp_b["nose_tip_x"]
    if face_x is None:
        face_x = source_w / 2

    return face_x, source_h / 2, eye_mid_y


# ── Tile-scoped crop helpers (mirror render_variants.py) ─────────────────────

def _get_tile_bounds_for_speaker(face_data: dict, speaker_index: int) -> Optional[dict]:
    """Look up tile_bounds for a specific speaker. Returns dict or None."""
    tile_bounds_list = face_data.get("tile_bounds")
    if not tile_bounds_list:
        return None
    for tb in tile_bounds_list:
        if tb.get("speaker_index") == speaker_index:
            return tb
    return None


def _calculate_tile_scoped_crop(tile_bounds: dict, speaker_coords: tuple, target_w: int, target_h: int):
    """Calculate crop scoped to a speaker's tile, offset to absolute frame coords."""
    face_x, face_y, eye_mid_y = speaker_coords
    tx, ty, tw, th = tile_bounds["tile_x"], tile_bounds["tile_y"], tile_bounds["tile_w"], tile_bounds["tile_h"]
    rel_x = (face_x - tx) if face_x is not None else None
    rel_y = (face_y - ty) if face_y is not None else None
    rel_eye_y = (eye_mid_y - ty) if eye_mid_y is not None else None
    crop = calculate_crop(tw, th, target_w, target_h, rel_x, rel_y, eye_mid_y=rel_eye_y)
    crop.crop_x += tx
    crop.crop_y += ty
    return crop


def _get_speaker_n_face_coords(face_data: dict, speaker_index: int, source_w: int, source_h: int):
    """Return (face_x, face_y, eye_mid_y) for speaker N from summary speakers list."""
    summary = face_data.get("summary", {})
    speakers = summary.get("speakers", [])
    for sp in speakers:
        if sp.get("index") == speaker_index:
            return sp.get("nose_x"), None, sp.get("eye_y")
    n_speakers = len(speakers) or 1
    x = source_w * (speaker_index / (n_speakers + 1))
    return x, source_h / 2, None


# ── Main rendering logic ─────────────────────────────────────────────────────

async def render_variant(
    raw_clip_path: str,
    out_path: str,
    variant_type: str,
    face_data: dict,
    clip_start: float,
    clip_end: float,
    source_w: int,
    source_h: int,
    out_dir: str,
) -> bool:
    """Render one variant. Returns True on success."""
    target_w, target_h = VARIANT_SPECS[variant_type]
    segments = face_data.get("segments", [])

    # Try dynamic segmented rendering for square/vertical/speaker variants
    if variant_type in ("square", "vertical", "speaker_a", "speaker_b", "square_a", "square_b"):
        overlapping = _get_overlapping_segments(segments, clip_start, clip_end)
        if len(overlapping) >= 2:
            print(f"  → {variant_type}: segmented rendering ({len(overlapping)} segments)")
            temp_parts = []
            try:
                for i, seg in enumerate(overlapping):
                    face_x, eye_mid_y = _get_face_coords_from_segment(seg, variant_type, source_w)
                    crop = calculate_crop(
                        source_w, source_h, target_w, target_h,
                        face_x, None, eye_mid_y=eye_mid_y,
                    )
                    seg_path = os.path.join(out_dir, f"_{variant_type}_seg{i}.mp4")
                    temp_parts.append(seg_path)
                    print(
                        f"     Seg {i+1}: {seg['clip_seg_start']:.2f}s→{seg['clip_seg_end']:.2f}s"
                        f"  type={seg['speaker_type']}  face_x={face_x:.0f}"
                        f"  crop=({crop.crop_x},{crop.crop_y},{crop.crop_width},{crop.crop_height})"
                    )
                    await _crop_and_scale(
                        raw_clip_path, seg_path,
                        crop.crop_x, crop.crop_y, crop.crop_width, crop.crop_height,
                        crop.output_width, crop.output_height,
                        start=seg["clip_seg_start"],
                        duration=seg["clip_seg_end"] - seg["clip_seg_start"],
                    )
                await _concatenate(temp_parts, out_path)
                return True
            except Exception as e:
                print(f"  ✗ Segmented render failed ({e}), falling back to static crop")
            finally:
                for p in temp_parts:
                    try:
                        os.remove(p)
                    except OSError:
                        pass

    # Static crop fallback
    face_x, face_y, eye_mid_y = _get_static_face_center(
        face_data, clip_start, clip_end, variant_type, source_w, source_h,
    )
    crop = calculate_crop(source_w, source_h, target_w, target_h, face_x, face_y, eye_mid_y=eye_mid_y)
    print(
        f"  → {variant_type}: static crop"
        f"  face_x={face_x:.0f}  eye_y={(eye_mid_y if eye_mid_y is not None else 0):.0f}"
        f"  crop=({crop.crop_x},{crop.crop_y},{crop.crop_width},{crop.crop_height})"
        f"  → {target_w}×{target_h}"
    )
    try:
        await _crop_and_scale(
            raw_clip_path, out_path,
            crop.crop_x, crop.crop_y, crop.crop_width, crop.crop_height,
            crop.output_width, crop.output_height,
        )
        return True
    except Exception as e:
        print(f"  ✗ Static crop failed: {e}")
        return False


async def run(args):
    video_path     = os.path.abspath(args.video)
    face_data_path = os.path.abspath(args.face_data)

    if not os.path.exists(video_path):
        print(f"ERROR: Video not found: {video_path}", file=sys.stderr)
        sys.exit(1)
    if not os.path.exists(face_data_path):
        print(f"ERROR: face_data.json not found: {face_data_path}", file=sys.stderr)
        print("       Run detect.py first to generate it.", file=sys.stderr)
        sys.exit(1)

    out_dir = os.path.abspath(args.out_dir or "face_test_output/render")
    os.makedirs(out_dir, exist_ok=True)

    print(f"Video     : {video_path}")
    print(f"Face data : {face_data_path}")
    print(f"Output    : {out_dir}")

    # Probe video
    duration, source_w, source_h = _ffprobe_video_size(video_path)
    clip_start = args.clip_start
    clip_end   = args.clip_end if args.clip_end is not None else duration
    clip_end   = min(clip_end, duration)

    # Load face data (needed before auto-selecting variants)
    with open(face_data_path) as f:
        face_data = json.load(f)
    if isinstance(face_data, list):
        face_data = {"samples": face_data, "summary": {}, "segments": []}

    # Auto-select variants based on face_data when none specified
    if args.variant:
        variants = args.variant
    else:
        variants = ["full_frame", "vertical", "square"]
        face_summary_count = face_data.get("summary", {}).get("speakers_count", 0)
        # Also check segments for max speakers_count (clip-range aware)
        seg_max = 0
        for seg in face_data.get("segments", []):
            if seg.get("end_time", 0) <= clip_start or seg.get("start_time", 0) >= clip_end:
                continue
            seg_max = max(seg_max, seg.get("speakers_count", 0))
        effective_count = max(face_summary_count, seg_max)
        if effective_count >= 1:
            variants.extend(["speaker_a", "square_a"])
        if effective_count >= 2:
            variants.extend(["speaker_b", "square_b"])
        print(f"Auto-detected speakers: {effective_count} (summary={face_summary_count}, segments_max={seg_max})")

    # Validate
    invalid = [v for v in variants if v not in VARIANT_SPECS]
    if invalid:
        print(f"ERROR: Unknown variant(s): {invalid}")
        print(f"       Valid: {list(VARIANT_SPECS.keys())}", file=sys.stderr)
        sys.exit(1)

    print(f"\nVideo size : {source_w}×{source_h}  duration={duration:.2f}s")
    print(f"Clip range : {clip_start:.2f}s → {clip_end:.2f}s  ({clip_end - clip_start:.2f}s)")
    print(f"Variants   : {variants}\n")

    segments = face_data.get("segments", [])
    print(f"Segments in face_data : {len(segments)}")
    for i, seg in enumerate(segments):
        print(
            f"  Seg {i+1}: {seg['start_time']:.2f}s→{seg['end_time']:.2f}s"
            f"  type={seg['speaker_type']}  faces={seg['speakers_count']}"
            f"  face_x={(f'{seg['face_x']:.0f}' if seg.get('face_x') is not None else 'none')}"
        )


    # Cut raw clip
    raw_clip_path = os.path.join(out_dir, "raw_clip.mp4")
    print(f"\nCutting raw clip → {raw_clip_path}")
    await _cut_segment(video_path, raw_clip_path, clip_start, clip_end)

    # Render each variant
    print(f"\nRendering {len(variants)} variant(s)...")
    results = {}
    for variant_type in variants:
        out_path = os.path.join(out_dir, f"{variant_type}.mp4")
        success  = await render_variant(
            raw_clip_path, out_path,
            variant_type, face_data,
            clip_start, clip_end,
            source_w, source_h,
            out_dir,
        )
        results[variant_type] = out_path if success else None

    # Render N-speaker per-speaker variants if tile_bounds exist
    speaker_list = face_data.get("summary", {}).get("speakers", [])
    if speaker_list and face_data.get("tile_bounds"):
        print(f"\nRendering N-speaker variants ({len(speaker_list)} speakers)...")
        for sp in speaker_list:
            idx = sp["index"]
            speaker_folder = os.path.join(out_dir, f"speaker_{idx}")
            os.makedirs(speaker_folder, exist_ok=True)

            face_x, face_y, eye_mid_y = _get_speaker_n_face_coords(face_data, idx, source_w, source_h)
            tile_bounds = _get_tile_bounds_for_speaker(face_data, idx)

            for vtype, (tw, th) in get_speaker_variant_specs(idx).items():
                # Use clean name inside speaker folder
                file_base = vtype.split("_", 2)[-1]  # "vertical" or "square"
                sp_out_path = os.path.join(speaker_folder, f"{file_base}.mp4")

                if tile_bounds:
                    crop = _calculate_tile_scoped_crop(tile_bounds, (face_x, face_y, eye_mid_y), tw, th)
                    print(
                        f"  → {vtype}: tile-scoped crop"
                        f"  tile=({tile_bounds['tile_x']},{tile_bounds['tile_y']},{tile_bounds['tile_w']},{tile_bounds['tile_h']})"
                        f"  crop=({crop.crop_x},{crop.crop_y},{crop.crop_width},{crop.crop_height})"
                        f"  → {tw}×{th}"
                    )
                else:
                    crop = calculate_crop(source_w, source_h, tw, th, face_x, face_y, eye_mid_y=eye_mid_y)
                    print(
                        f"  → {vtype}: full-frame crop (no tile_bounds)"
                        f"  crop=({crop.crop_x},{crop.crop_y},{crop.crop_width},{crop.crop_height})"
                        f"  → {tw}×{th}"
                    )

                try:
                    await _crop_and_scale(
                        raw_clip_path, sp_out_path,
                        crop.crop_x, crop.crop_y, crop.crop_width, crop.crop_height,
                        crop.output_width, crop.output_height,
                    )
                    results[vtype] = sp_out_path
                except Exception as e:
                    print(f"  ✗ {vtype} failed: {e}")
                    results[vtype] = None

    # Summary
    print("\n" + "─" * 60)
    print("RESULTS")
    print("─" * 60)
    for vtype, path in results.items():
        if path and os.path.exists(path):
            size_mb = os.path.getsize(path) / 1024 / 1024
            print(f"  ✓  {vtype:<15}  {size_mb:.1f} MB  →  {path}")
        else:
            print(f"  ✗  {vtype:<15}  FAILED")
    print("─" * 60)


def main():
    parser = argparse.ArgumentParser(
        description="Render crop variants from a video using face_data.json",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("video",      help="Path to input video file")
    parser.add_argument("face_data",  help="Path to face_data.json (from detect.py)")
    parser.add_argument("--variant",  action="append", dest="variant",
                        choices=list(VARIANT_SPECS.keys()),
                        help="Variant to render (can be passed multiple times). "
                             "Default: vertical square")
    parser.add_argument("--clip-start", type=float, default=0.0,
                        help="Clip start time in seconds (default: 0.0)")
    parser.add_argument("--clip-end",   type=float, default=None,
                        help="Clip end time in seconds (default: full video)")
    parser.add_argument("--out-dir",  default=None,
                        help="Output directory (default: ./face_test_output/render/)")
    args = parser.parse_args()
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
