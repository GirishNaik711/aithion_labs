# Speaker Variant Crop — Math, Algorithm & Process Report

## Overview

Producing a single-speaker vertical (1080×1920) or square (1080×1080) variant from a video involves three stages:

1. Locate the speaker — get their face position in the source frame
2. Determine the crop window — compute a rectangle to extract from the source
3. Crop + Scale — extract that rectangle and scale it to the final output size

The algorithm is the same regardless of whether there are 2, 6, or 9 speakers. What changes is how the "source region" is defined — either the full frame (2-speaker) or a single Zoom tile (N-speaker).

---

## Stage 1: Locate the Speaker

### 2-Speaker Mode (standard)

Face detection runs YOLO on sampled frames and produces a summary with median coordinates:

    summary.speaker_a_nose_x = 480    (horizontal center of speaker A's face)
    summary.speaker_a_eye_y  = 290    (vertical position of their eyes)
    summary.speaker_b_nose_x = 1440
    summary.speaker_b_eye_y  = 295

The function _get_face_center_and_eye() looks up the right speaker based on variant type (speaker_a, speaker_b, etc.).

### N-Speaker Mode (Zoom grid)

Face detection finds all N faces, sorts them left-to-right/top-to-bottom, assigns speaker_index = 1, 2, 3..., then computes per-speaker medians:

    summary.speakers = [
      {"index": 1, "nose_x": 320, "nose_y": 180, "eye_y": 160},
      {"index": 2, "nose_x": 960, "nose_y": 180, "eye_y": 160},
      ...
    ]

These coordinates are in full-frame pixel space (e.g., 0-1920 for x, 0-1080 for y).

IMPORTANT: For N-speaker mode, the face nose_x/nose_y tells us where in the full frame the face is, but we need to crop to just their tile first. This is the root cause of the bug where all 6 speakers appear in a "single speaker" crop.

---

## Stage 2: Determine the Crop Window

This is where the core math lives, inside calculate_crop().

### Inputs

    source_width   — Width of the region to crop FROM (1920 for full frame, or 640 for a tile)
    source_height  — Height of the region to crop FROM (1080 for full frame, or 360 for a tile)
    target_width   — Desired output width (1080)
    target_height  — Desired output height (1920 for vertical, 1080 for square)
    face_x         — Speaker's nose X position (within source region)
    eye_mid_y      — Speaker's eye Y position (within source region)
    headroom_ratio — How far down from crop top to place the eyes (0.30 = 30%)

### Step 2a: Compute Crop Dimensions

The algorithm preserves the target aspect ratio while maximizing the crop area within the source:

    target_aspect = target_width / target_height
    source_aspect = source_width / source_height

Two cases:

    If target_aspect > source_aspect:
        Target is WIDER than source — use full source width, trim height
        crop_width  = source_width
        crop_height = source_width / target_aspect

    If target_aspect <= source_aspect:
        Target is TALLER than source — use full source height, trim width
        crop_height = source_height
        crop_width  = source_height * target_aspect

### Step 2b: Position the Crop Window (Horizontal)

Center the crop on the speaker's nose:

    center_x = face_x        (or source_width/2 if no face detected)
    crop_x   = center_x - crop_width/2

### Step 2c: Position the Crop Window (Vertical)

Uses eye-based headroom anchoring. Instead of centering the face vertically, it places the eyes at 30% from the top of the crop — this gives natural-looking headroom above the subject:

    If eye_mid_y is available AND crop_height < source_height:
        crop_y = eye_mid_y - 0.30 * crop_height
        (eyes are positioned 30% from the top of the crop)

    Else if face_y is available:
        crop_y = face_y - crop_height/2
        (center vertically on the face)

    Else:
        crop_y = (source_height - crop_height) / 2
        (center in the frame)

### Step 2d: Boundary Clamping

Prevent the crop window from going outside the source:

    crop_x = clamp(crop_x, 0, source_width - crop_width)
    crop_y = clamp(crop_y, 0, source_height - crop_height)

### Output

    CropParams(crop_x, crop_y, crop_width, crop_height, output_width, output_height)

FFmpeg then applies: crop=crop_width:crop_height:crop_x:crop_y, scale=output_width:output_height

---

## Worked Examples

### Example A: Vertical crop from a 2-speaker interview (1920x1080)

    Source:  1920 x 1080
    Target:  1080 x 1920 (vertical, 9:16)
    Face:    nose_x=480, eye_y=290

    target_aspect = 1080/1920 = 0.5625
    source_aspect = 1920/1080 = 1.778

    Since 0.5625 < 1.778 → target is TALLER:
      crop_height = 1080 (full source height)
      crop_width  = 1080 * 0.5625 = 607px

    Horizontal: crop_x = 480 - 607/2 = 176
    Vertical:   crop_height = source_height, no vertical room to pan
                crop_y = 0

    Clamp: crop_x = max(0, min(176, 1920-607)) = 176 OK

    Result: crop(607, 1080) at position (176, 0) → scale to 1080x1920

    The 607x1080 strip centered on the speaker's face captures just them.

### Example B: Square crop from a 2-speaker interview (1920x1080)

    Source:  1920 x 1080
    Target:  1080 x 1080 (square, 1:1)
    Face:    nose_x=480, eye_y=290

    target_aspect = 1.0
    source_aspect = 1.778

    Since 1.0 < 1.778 → target is TALLER:
      crop_height = 1080 (full frame height)
      crop_width  = 1080 * 1.0 = 1080px

    crop_x = 480 - 1080/2 = -60 → clamped to 0
    crop_y = 0 (no vertical room)

    Result: crop(1080, 1080) at (0, 0) → scale to 1080x1080

    This captures roughly the left 56% of the frame — fine for a 2-speaker
    interview where speaker A is on the left.

### Example C: Square crop — THE BUG (9-speaker Zoom, full-frame crop)

    Source:  1920 x 1080 (FULL FRAME — this is the problem)
    Target:  1080 x 1080 (square)
    Face:    nose_x=320 (speaker 1, top-left of 3x3 grid)

    crop_height = 1080 (ENTIRE frame height = all 3 rows!)
    crop_width  = 1080

    Result: 1080x1080 from full frame → shows ~6 of 9 speakers

### Example D: Square crop — THE FIX (9-speaker Zoom, tile-scoped crop)

    Grid: 3 cols x 3 rows → each tile = 640 x 360
    Speaker 1 tile: (0, 0, 640, 360)

    Source:  640 x 360 (JUST THE TILE)
    Target:  1080 x 1080 (square)
    Face:    nose_x=320 (relative to tile), eye_y=160 (relative to tile)

    target_aspect = 1.0
    source_aspect = 640/360 = 1.778

    Since 1.0 < 1.778 → target is TALLER:
      crop_height = 360 (full tile height)
      crop_width  = 360 * 1.0 = 360px

    crop_x = 320 - 360/2 = 140
    crop_y = 0 (no vertical room to pan within tile)

    Result: crop(360, 360) at tile-relative(140, 0)
            Translate to full-frame: (140+0, 0+0) = (140, 0)
            Scale to 1080x1080

    Shows ONLY speaker 1, centered on their face.

### Example E: Vertical crop — THE FIX (9-speaker Zoom, tile-scoped crop)

    Tile: 640 x 360 (speaker 1)
    Target: 1080 x 1920 (vertical, 9:16)

    target_aspect = 0.5625
    source_aspect = 1.778

    crop_height = 360
    crop_width  = 360 * 0.5625 = 202px

    crop_x = 320 - 202/2 = 219
    crop_y = 0

    Result: crop(202, 360) at tile-relative(219, 0)
            Translate to full-frame: (219, 0)
            Scale to 1080x1920

    A narrow vertical strip of speaker 1's face, scaled to full 9:16.

---

## The Complete Pipeline

    Source Video (1920x1080)
            |
            v
    Is N-Speaker Mode?
       /          \
      No           Yes
      |             |
      v             v
    Get face      Infer grid layout
    coords from   (e.g. 3x3 → tile 640x360)
    summary           |
    (nose_x,          v
     eye_y)       Get speaker's tile bounds
      |           + face coords relative to tile
      |               |
      v               v
    calculate_crop    calculate_crop
    source = full     source = tile size
    frame (1920x1080) (640x360)
      |               |
      |               v
      |           Translate crop_x/y
      |           back to full frame
      |           (+= tile_x, tile_y)
      |               |
      v               v
    FFmpeg: crop + scale
            |
            v
    Output: 1080x1920 (vertical)
         or 1080x1080 (square)

---

## Key Insight

calculate_crop() itself never changes. The algorithm is always:

1. Fit the target aspect ratio inside the source dimensions
2. Center on the face horizontally
3. Apply headroom anchoring vertically
4. Clamp to boundaries

What changes between 2-speaker and N-speaker is the "source" that gets passed in:

- 2-speaker: source = full frame (1920x1080)
- N-speaker: source = one speaker's tile (e.g., 640x360)

The tile extraction is what isolates a single speaker.
The crop within the tile then fine-tunes the framing.


===================================================================
PROBLEM STATEMENT 1 — VERTICAL CROP IS FUNDAMENTALLY BROKEN
FOR N-SPEAKER ZOOM TILES
===================================================================

OBSERVED BEHAVIOR:

    Harris vertical — Output is almost entirely blank wall/ceiling.
        The person's head is barely visible in the bottom-right corner.
        90%+ of the frame is wasted background.

    Justin vertical — Output shows the shoulder and torso, but
        the face is cut off on the right edge. Only the back of
        the head is visible.

ROOT CAUSE — ASPECT RATIO MISMATCH:

    The core problem is that Zoom tiles are landscape (~16:9)
    and the vertical target is portrait (9:16). These are
    OPPOSITE orientations.

    When calculate_crop() fits a 9:16 target inside a 16:9 source,
    it uses the full source height but produces an extremely narrow
    crop width:

    Tile:   640 x 360  (aspect = 1.778, landscape)
    Target: 1080 x 1920 (aspect = 0.5625, portrait)

    crop_height = 360 (full tile height — cannot go taller)
    crop_width  = 360 * 0.5625 = 202px

    So the crop is a 202x360 strip — only 31.6% of the tile width.

WHY THIS CAUSES THE PROBLEMS SEEN:

    1. EXTREME SENSITIVITY TO FACE POSITION —
       The 202px strip must be placed exactly on the face.
       In a Zoom webcam feed, people often sit off-center —
       slightly left or right of their camera.

       If the face detector reports nose_x = 350 but the actual
       nose is at 300, the 202px strip (centered at 350) spans
       x=249 to x=451. The face at x=300 is now at the far left
       edge of the crop, or partially outside it.

       Even a 50px error (which is common with YOLO on low-res
       tiles) shifts the face from centered to edge-clipped.

    2. HEADROOM ANCHORING PUSHES FACE DOWN —
       eye_mid_y anchoring places the eyes at 30% from the top.
       On a 360px tall crop:
           crop_y = eye_y - 0.30 * 360 = eye_y - 108

       If eye_y = 160 (midway in tile):
           crop_y = 160 - 108 = 52

       This is designed for tall sources where there's room to pan
       vertically. In a 360px tile where crop_height = 360 (full
       height), there IS no vertical room to pan, but if the
       condition check fails and headroom is applied, the crop_y
       shifts, potentially pushing the face to the bottom.

    3. EXTREME UPSCALING = PIXELATED OUTPUT —
       A 202x360 patch is scaled to 1080x1920.
       That's a 5.3x upscale. The output will be severely
       pixelated and blurry — unusable for professional content.

    4. ONLY 31.6% OF THE TILE IS CAPTURED —
       Even with perfect face centering, a 202px strip from a
       640px-wide tile captures barely any context. The speaker's
       shoulders, hands, and environment are completely lost.

MATH FOR DIFFERENT GRID SIZES:

    Grid    Tile Size    Crop Width    % of Tile    Upscale Factor
    -----   ---------    ----------    ---------    --------------
    2x2     960 x 540    304px         31.6%        3.6x
    2x3     960 x 360    202px         21.1%        5.3x
    3x3     640 x 360    202px         31.6%        5.3x
    3x4     640 x 270    152px         23.7%        7.1x
    4x4     480 x 270    152px         31.6%        7.1x

    All grid sizes produce the same problem: VERY narrow crops
    with heavy upscaling. Larger grids are even worse.

CONCLUSION FOR VERTICAL:

    The current algorithm (fit 9:16 inside tile, crop a narrow
    strip) does NOT work for Zoom tiles. The approach is
    mathematically sound for 2-speaker full-frame crops where
    the source is 1920x1080 and the 607px strip contains a
    full person. But for small tiles (640x360 or less), the
    narrow strip captures almost nothing useful.

    This is NOT a bug in calculate_crop() — it is doing the
    correct math. The problem is that the APPROACH of fitting
    a portrait crop inside a landscape tile is the wrong
    strategy for Zoom grid videos.


===================================================================
PROBLEM STATEMENT 2 — SQUARE CROP HAS SIMILAR BUT LESS SEVERE
ISSUES FOR N-SPEAKER ZOOM TILES
===================================================================

OBSERVED BEHAVIOR:

    The square crop performs better than vertical but still exhibits
    problems with face centering. Depending on the speaker's
    position within their webcam feed, the face may be partially
    cut off or positioned at the edge of the frame.

THE MATH:

    Tile:   640 x 360  (aspect = 1.778)
    Target: 1080 x 1080 (aspect = 1.0)

    crop_height = 360 (full tile height)
    crop_width  = 360 * 1.0 = 360px

    The crop is 360x360 — capturing 56.3% of the tile width.
    This is BETTER than vertical (31.6%) but still loses 43.7%
    of the tile.

WHY SQUARE IS LESS SEVERE BUT STILL PROBLEMATIC:

    1. CENTERING ERRORS ARE MORE FORGIVING —
       With 360px of width, a 50px face detection error still
       keeps the face mostly in frame. But speakers who sit
       far off-center in their webcam may still get clipped.

    2. STILL LOSES SIGNIFICANT CONTEXT —
       360px from a 640px tile cuts off the speaker's arms,
       part of their shoulders, and environmental context.
       The output feels zoomed-in and claustrophobic.

    3. MODERATE UPSCALING —
       360x360 scaled to 1080x1080 is a 3x upscale. Noticeable
       softness but less extreme than vertical's 5.3x.

MATH FOR DIFFERENT GRID SIZES:

    Grid    Tile Size    Crop Size    % of Tile W    Upscale
    -----   ---------    ---------    -----------    -------
    2x2     960 x 540    540x540      56.3%          2.0x
    2x3     960 x 360    360x360      37.5%          3.0x
    3x3     640 x 360    360x360      56.3%          3.0x
    3x4     640 x 270    270x270      42.2%          4.0x
    4x4     480 x 270    270x270      56.3%          4.0x

    Square is consistently better than vertical because the 1:1
    ratio does not fight the tile's landscape orientation as
    extremely. But 3x-4x upscaling still degrades quality.

CONCLUSION FOR SQUARE:

    Square crops from Zoom tiles are borderline usable — the
    framing is decent when the speaker is centered in their
    webcam, but quality suffers from upscaling. The main risk
    is speakers who sit off-center, where the 360px window
    clips part of their face.


===================================================================
SUMMARY — WHAT NEEDS TO CHANGE
===================================================================

    Both vertical and square crops fail because calculate_crop()
    tries to extract a TARGET-ASPECT-RATIO-SHAPED patch from
    inside a small Zoom tile. When the target aspect is very
    different from the tile aspect (especially vertical from
    landscape), the crop becomes absurdly narrow.

    The correct approach for N-speaker Zoom tiles should be:

    OPTION A — USE THE FULL TILE + PAD
        Instead of cropping within the tile, use the ENTIRE tile
        (640x360) and add padding (black bars or blurred background)
        to reach the target aspect ratio.

        For vertical (1080x1920):
            - Use full tile: 640x360 scaled to 1080x607
            - Add blurred/black bars: 656px top + 657px bottom
            - Speaker is fully visible, centered, no face clipping

        For square (1080x1080):
            - Use full tile: 640x360 scaled to 1080x607
            - Add blurred/black bars: 236px top + 237px bottom
            - Speaker is fully visible with full context

    OPTION B — FACE-CENTERED ZOOM + PAD
        Crop a face-centered region from the tile (slightly
        tighter than full tile) and pad the remaining space.

        For vertical:
            - Crop a region around the face: ~400x360 from tile
            - Scale to 1080x972
            - Pad top/bottom to reach 1080x1920
            - Better framing than full tile, still no clipping

        For square:
            - Use full tile height, crop width to ~400px centered on face
            - Scale to 1080x972
            - Add small bars to reach 1080x1080
            - Tighter framing while keeping face fully visible

    OPTION C — FACE-ONLY CROP (NO PADDING, ACCEPT QUALITY LOSS)
        Keep the current approach but enforce a MINIMUM crop size
        to prevent the strip from being too narrow.

        Minimum crop width = max(calculated_width, tile_width * 0.6)

        This ensures the crop is never narrower than 60% of the
        tile, keeping the face in frame. Upscaling is still heavy
        but the framing is guaranteed to work.

    RECOMMENDED: Option A or B for professional-quality output.
    Option C as a quick fix if padding is not feasible.
