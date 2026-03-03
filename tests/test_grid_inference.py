"""Tests for grid inference algorithm."""

import pytest
from backend.utils.grid_inference import infer_grid_and_tile_bounds, TileBounds


def _make_speakers(positions):
    """Helper: positions = [(nose_x, nose_y), ...] → list of speaker dicts."""
    return [
        {"index": i + 1, "nose_x": x, "nose_y": y, "eye_y": y - 30}
        for i, (x, y) in enumerate(positions)
    ]


class TestGridInference:
    """Test infer_grid_and_tile_bounds with various grid configurations."""

    def test_1_speaker_returns_none(self):
        speakers = _make_speakers([(960, 540)])
        result = infer_grid_and_tile_bounds(speakers, 1920, 1080)
        assert result is None

    def test_2_speakers_returns_none(self):
        speakers = _make_speakers([(480, 540), (1440, 540)])
        result = infer_grid_and_tile_bounds(speakers, 1920, 1080)
        assert result is None

    def test_4_speakers_2x2(self):
        # 2x2 grid: 1920x1080 → tiles of 960x540
        speakers = _make_speakers([
            (480, 270),   # top-left
            (1440, 270),  # top-right
            (480, 810),   # bottom-left
            (1440, 810),  # bottom-right
        ])
        result = infer_grid_and_tile_bounds(speakers, 1920, 1080)
        assert result is not None
        assert len(result) == 4

        # All tiles should be 960x540
        for tb in result:
            assert tb.tile_w == 960
            assert tb.tile_h == 540

        # Check tile positions
        tiles_by_speaker = {tb.speaker_index: tb for tb in result}
        # Top-left speaker
        tl = tiles_by_speaker[1]
        assert tl.tile_x == 0
        assert tl.tile_y == 0
        # Top-right speaker
        tr = tiles_by_speaker[2]
        assert tr.tile_x == 960
        assert tr.tile_y == 0
        # Bottom-left speaker
        bl = tiles_by_speaker[3]
        assert bl.tile_x == 0
        assert bl.tile_y == 540
        # Bottom-right speaker
        br = tiles_by_speaker[4]
        assert br.tile_x == 960
        assert br.tile_y == 540

    def test_6_speakers_2x3(self):
        # 2 columns x 3 rows → tiles of 960x360
        speakers = _make_speakers([
            (480, 180),   # row 0 left
            (1440, 180),  # row 0 right
            (480, 540),   # row 1 left
            (1440, 540),  # row 1 right
            (480, 900),   # row 2 left
            (1440, 900),  # row 2 right
        ])
        result = infer_grid_and_tile_bounds(speakers, 1920, 1080)
        assert result is not None
        assert len(result) == 6

        for tb in result:
            assert tb.tile_w == 960
            assert tb.tile_h == 360

    def test_9_speakers_3x3(self):
        # 3x3 grid: tiles of 640x360
        speakers = _make_speakers([
            (320, 180),  (960, 180),  (1600, 180),   # row 0
            (320, 540),  (960, 540),  (1600, 540),   # row 1
            (320, 900),  (960, 900),  (1600, 900),   # row 2
        ])
        result = infer_grid_and_tile_bounds(speakers, 1920, 1080)
        assert result is not None
        assert len(result) == 9

        for tb in result:
            assert tb.tile_w == 640
            assert tb.tile_h == 360

    def test_7_speakers_3_3_1_centered(self):
        # 3+3+1 grid: 3 cols, 3 rows, last row has 1 centered speaker
        speakers = _make_speakers([
            (320, 180),  (960, 180),  (1600, 180),   # row 0
            (320, 540),  (960, 540),  (1600, 540),   # row 1
            (960, 900),                               # row 2: centered
        ])
        result = infer_grid_and_tile_bounds(speakers, 1920, 1080)
        assert result is not None
        assert len(result) == 7

        # All tiles should be 640x360 (based on 3 cols, 3 rows)
        for tb in result:
            assert tb.tile_w == 640
            assert tb.tile_h == 360

        # The last speaker (row 2, 1 item) should be centered
        last_speaker = [tb for tb in result if tb.tile_y == 720]
        assert len(last_speaker) == 1
        # Center offset: (1920 - 1*640) / 2 = 640
        assert last_speaker[0].tile_x == 640

    def test_5_speakers_3_2_centered(self):
        # 3+2 grid: 3 cols, 2 rows, second row has 2 speakers
        speakers = _make_speakers([
            (320, 270),  (960, 270),  (1600, 270),   # row 0
            (640, 810),  (1280, 810),                 # row 1: 2 speakers
        ])
        result = infer_grid_and_tile_bounds(speakers, 1920, 1080)
        assert result is not None
        assert len(result) == 5

        # Tiles: 640x540 (3 cols, 2 rows)
        for tb in result:
            assert tb.tile_w == 640
            assert tb.tile_h == 540

        # Row 1 speakers should be centered: offset = (1920 - 2*640) / 2 = 320
        row1 = sorted([tb for tb in result if tb.tile_y == 540], key=lambda t: t.tile_x)
        assert len(row1) == 2
        assert row1[0].tile_x == 320
        assert row1[1].tile_x == 960

    def test_12_speakers_4x3(self):
        # 4 columns x 3 rows on 1920x1080 → tiles of 480x360
        speakers = _make_speakers([
            (240, 180), (720, 180), (1200, 180), (1680, 180),   # row 0
            (240, 540), (720, 540), (1200, 540), (1680, 540),   # row 1
            (240, 900), (720, 900), (1200, 900), (1680, 900),   # row 2
        ])
        result = infer_grid_and_tile_bounds(speakers, 1920, 1080)
        assert result is not None
        assert len(result) == 12
        for tb in result:
            assert tb.tile_w == 480
            assert tb.tile_h == 360

    def test_nose_outside_tile_still_returns_result(self):
        """Grid inference warns but still returns tiles if nose is outside tile bounds."""
        # Speaker 2 has nose_x way off from expected tile position
        speakers = _make_speakers([
            (480, 270),
            (100, 270),   # nose_x=100 but should be in right tile (960-1920)
            (480, 810),
            (1440, 810),
        ])
        result = infer_grid_and_tile_bounds(speakers, 1920, 1080)
        # Should still return tiles (with warnings logged)
        assert result is not None
        assert len(result) == 4

    def test_speaker_indices_preserved(self):
        """Speaker indices from input are preserved in output TileBounds."""
        speakers = [
            {"index": 3, "nose_x": 480, "nose_y": 270, "eye_y": 240},
            {"index": 5, "nose_x": 1440, "nose_y": 270, "eye_y": 240},
            {"index": 7, "nose_x": 480, "nose_y": 810, "eye_y": 780},
        ]
        result = infer_grid_and_tile_bounds(speakers, 1920, 1080)
        assert result is not None
        indices = {tb.speaker_index for tb in result}
        assert indices == {3, 5, 7}

    def test_custom_min_speakers(self):
        """Respects min_speakers_for_grid parameter."""
        speakers = _make_speakers([
            (480, 270), (1440, 270), (480, 810),
        ])
        # Default min=3, should work
        result = infer_grid_and_tile_bounds(speakers, 1920, 1080)
        assert result is not None

        # Set min=4, should return None
        result = infer_grid_and_tile_bounds(speakers, 1920, 1080, min_speakers_for_grid=4)
        assert result is None
