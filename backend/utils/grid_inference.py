"""
Grid Inference for N-Speaker Zoom/Video Calls
==============================================
Infers tile grid layout from detected speaker positions and returns
per-speaker tile bounds for tile-scoped cropping.

Pure utility — no DB/config imports.
"""

import logging
from dataclasses import dataclass
from typing import List, Optional

logger = logging.getLogger(__name__)

ROW_GAP_THRESHOLD_RATIO = 0.15  # new row when Y gap > 15% of frame height
MIN_TILE_RATIO = 0.10           # tile must be ≥10% of frame in each dimension


@dataclass
class TileBounds:
    tile_x: int       # left edge (absolute frame pixels)
    tile_y: int       # top edge
    tile_w: int       # tile width
    tile_h: int       # tile height
    speaker_index: int


def infer_grid_and_tile_bounds(
    speakers: list,
    source_w: int,
    source_h: int,
    min_speakers_for_grid: int = 3,
) -> Optional[List[TileBounds]]:
    """
    Infer a grid layout from speaker positions and return tile bounds.

    Args:
        speakers: List of dicts with at least 'index', 'nose_x', 'nose_y' keys
                  (from summary["speakers"] in face data JSON).
        source_w: Source video width in pixels.
        source_h: Source video height in pixels.
        min_speakers_for_grid: Minimum speakers needed to attempt grid inference.

    Returns:
        List of TileBounds if a valid grid was inferred, None otherwise.
    """
    if len(speakers) < min_speakers_for_grid:
        return None

    # Step 1: Cluster rows by nose_y
    sorted_speakers = sorted(speakers, key=lambda s: s.get("nose_y", 0))
    row_gap_threshold = source_h * ROW_GAP_THRESHOLD_RATIO

    rows: List[list] = [[sorted_speakers[0]]]
    for sp in sorted_speakers[1:]:
        last_y = rows[-1][-1].get("nose_y", 0)
        curr_y = sp.get("nose_y", 0)
        if curr_y - last_y > row_gap_threshold:
            rows.append([sp])
        else:
            rows[-1].append(sp)

    num_rows = len(rows)
    num_cols = max(len(row) for row in rows)

    # Step 2: Compute tile dimensions
    tile_w = int(source_w / num_cols)
    tile_h = int(source_h / num_rows)

    # Step 3: Sanity check — tiles must be ≥ MIN_TILE_RATIO of frame
    if tile_w < source_w * MIN_TILE_RATIO or tile_h < source_h * MIN_TILE_RATIO:
        logger.warning(
            "Grid tiles too small (%dx%d for %dx%d frame), skipping grid inference",
            tile_w, tile_h, source_w, source_h,
        )
        return None

    # Step 4: Assign tiles — sort each row left→right, center under-filled rows
    result: List[TileBounds] = []
    for row_idx, row in enumerate(rows):
        row_sorted = sorted(row, key=lambda s: s.get("nose_x", 0))
        row_cols = len(row_sorted)

        # Center offset for under-filled rows (e.g., 7 speakers = 3+3+1)
        offset_x = int((source_w - row_cols * tile_w) / 2)
        tile_y = row_idx * tile_h

        for col_idx, sp in enumerate(row_sorted):
            tile_x = offset_x + col_idx * tile_w
            speaker_idx = sp.get("index", col_idx + 1)

            tb = TileBounds(
                tile_x=tile_x,
                tile_y=tile_y,
                tile_w=tile_w,
                tile_h=tile_h,
                speaker_index=speaker_idx,
            )

            # Step 5: Validate — warn if speaker's nose falls outside their tile
            nose_x = sp.get("nose_x", 0)
            nose_y = sp.get("nose_y", 0)
            if not (tile_x <= nose_x <= tile_x + tile_w):
                logger.warning(
                    "Speaker %d nose_x=%.0f outside tile [%d, %d]",
                    speaker_idx, nose_x, tile_x, tile_x + tile_w,
                )
            if not (tile_y <= nose_y <= tile_y + tile_h):
                logger.warning(
                    "Speaker %d nose_y=%.0f outside tile [%d, %d]",
                    speaker_idx, nose_y, tile_y, tile_y + tile_h,
                )

            result.append(tb)

    return result
