# Face Detection & Segment Test Scripts

Two standalone scripts to test the face detection and segmented rendering
pipeline against any video file, without running the full workflow.

## Prerequisites

- Python venv activated (`source venv/bin/activate` or `.\venv\Scripts\Activate.ps1`)
- FFmpeg on PATH
- YOLOv8n ONNX model at `backend/ai_models/yolov8n-face.onnx`

---

## Step 1 — detect.py

Runs the exact same frame-sampling, face detection, and segment-building
logic as the `DETECT_FACES` workflow stage.  Outputs a `face_data.json`.

```bash
# Basic usage — sample every 2s, print timeline, save JSON
python scripts/test_face_segments/detect.py path/to/video.mp4

# Save extracted frames alongside the JSON (good for visual verification)
python scripts/test_face_segments/detect.py path/to/video.mp4 --save-frames

# Denser sampling (every 1s) for short clips
python scripts/test_face_segments/detect.py path/to/video.mp4 --interval 1.0

# Custom output directory
python scripts/test_face_segments/detect.py path/to/video.mp4 --out-dir ./my_test
```

**Output:**
```
face_test_output/<video_name>/
  face_data.json      ← feed this into render.py
  frame_0.00s.jpg     ← only with --save-frames
  frame_2.00s.jpg
  ...
```

**Console output includes:**
- Per-sample table: timestamp, face count, speaker type, face_x, eye_y
- Segment list with time ranges, speaker type, face position
- ASCII timeline bar showing the shot structure

---

## Step 2 — render.py

Renders one or more crop variants for a clip range, using the `face_data.json`
from detect.py.  Uses the same segmented rendering logic as `RENDER_VARIANTS`.

```bash
# Render vertical + square for the full video (default)
python scripts/test_face_segments/render.py video.mp4 face_test_output/video/face_data.json

# Render a specific time range (e.g. 10s–30s clip)
python scripts/test_face_segments/render.py video.mp4 face_data.json \
    --clip-start 10 --clip-end 30

# Render specific variants
python scripts/test_face_segments/render.py video.mp4 face_data.json \
    --variant speaker_a --variant speaker_b

# All variants, custom clip, custom output dir
python scripts/test_face_segments/render.py video.mp4 face_data.json \
    --clip-start 5 --clip-end 25 \
    --variant vertical --variant square --variant speaker_a --variant speaker_b \
    --out-dir ./render_test
```

**Available variants:** `vertical`, `square`, `speaker_a`, `speaker_b`, `square_a`, `square_b`, `full_frame`

**Output:**
```
face_test_output/render/
  raw_clip.mp4        ← cut clip (no crop)
  vertical.mp4        ← 1080×1920, dynamic segmented crop if 2+ segments
  square.mp4          ← 1080×1080, dynamic segmented crop if 2+ segments
  speaker_a.mp4       ← 1080×1920, static crop centered on left speaker
  speaker_b.mp4       ← 1080×1920, static crop centered on right speaker
```

---

## Typical workflow for your 2-speaker → 1-speaker video

```bash
# 1. Run detection — see the segments it finds
python scripts/test_face_segments/detect.py myvideo.mp4 --save-frames

# 2. Inspect the segment table and ASCII timeline in the output
#    You should see 2+ segments where the type changes from "both" → "a" or "b"

# 3. Render vertical + square to verify the crop window transitions at the cut
python scripts/test_face_segments/render.py myvideo.mp4 \
    face_test_output/myvideo/face_data.json \
    --variant vertical --variant square

# 4. Render a specific clip range if needed
python scripts/test_face_segments/render.py myvideo.mp4 \
    face_test_output/myvideo/face_data.json \
    --clip-start 5 --clip-end 25 --variant vertical
```

---

## Tuning tips

| Problem | Fix |
|---------|-----|
| Too many segments (false cuts) | Increase `JUMP_THRESHOLD_RATIO` in detect.py (e.g. 0.30) |
| Shot changes not detected | Decrease `JUMP_THRESHOLD_RATIO` (e.g. 0.15) or `--interval 1.0` |
| Wrong crop on single-speaker shot | Check `speaker_type` in segment table; may need `--save-frames` to inspect |
| Face not detected in some frames | Check saved frames — bad lighting or small face size at that timestamp |

++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++++

Here's what was created:                                                                                                                                                                                   
  scripts/test_face_segments/                                                                                                                                                                                detect.py    ← Step 1: face detection + segment analysis                                                                                                                                                 render.py    ← Step 2: render crop variants using the face_data.json                                                                                                                                     README.md    ← Usage guide                                                                                                                                                                                                                                                                                                                                                                                    
  ---
  How to use

  Step 1 — Run detection on your video:
  python scripts/test_face_segments/detect.py path/to/video.mp4 --save-frames

  This prints a sample table + segment list + ASCII timeline, then saves face_test_output/<video_name>/face_data.json. With --save-frames you also get the extracted JPEG frames so you can visually     
  verify what the detector saw.

  Step 2 — Render variants:
  python scripts/test_face_segments/render.py path/to/video.mp4 \
      face_test_output/<video_name>/face_data.json \
      --variant vertical --variant square \
      --clip-start 5 --clip-end 30




  This cuts the clip, then renders each variant — using segmented rendering (per-shot crop + concatenate) if 2+ segments overlap the clip range, or falling back to static crop otherwise. The console   
  shows exactly which segments were matched and what crop coordinates were used.

  For your 2-speaker → 1-speaker video: you should see the segment table show a both segment followed by an a or b segment, and the vertical.mp4 output will reframe at the cut point.