import pytest

from backend.utils.crop_calculator import CropParams, calculate_crop, VARIANT_SPECS


class TestCalculateCropStandard:
    """Test calculate_crop with standard 1920x1080 source to each variant."""

    def test_full_frame_1920x1080(self):
        result = calculate_crop(1920, 1080, 1920, 1080)
        assert result.output_width == 1920
        assert result.output_height == 1080
        # Same aspect ratio — no cropping needed
        assert result.crop_width == 1920
        assert result.crop_height == 1080
        assert result.crop_x == 0
        assert result.crop_y == 0

    def test_vertical_1080x1920(self):
        result = calculate_crop(1920, 1080, 1080, 1920)
        assert result.output_width == 1080
        assert result.output_height == 1920
        # Target is taller — crop left/right
        assert result.crop_height == 1080
        assert result.crop_width == int(1080 * (1080 / 1920))
        assert result.crop_x >= 0
        assert result.crop_y >= 0

    def test_square_1080x1080(self):
        result = calculate_crop(1920, 1080, 1080, 1080)
        assert result.output_width == 1080
        assert result.output_height == 1080
        # Target is taller (square vs landscape) — crop left/right
        assert result.crop_height == 1080
        assert result.crop_width == 1080
        assert result.crop_x >= 0
        assert result.crop_y == 0

    def test_speaker_a_1080x1920(self):
        result = calculate_crop(1920, 1080, 1080, 1920)
        assert result.output_width == 1080
        assert result.output_height == 1920

    def test_speaker_b_1080x1920(self):
        result = calculate_crop(1920, 1080, 1080, 1920)
        assert result.output_width == 1080
        assert result.output_height == 1920


class TestFaceCentering:
    """Test face position centering logic."""

    def test_face_at_center_produces_centered_crop(self):
        result = calculate_crop(1920, 1080, 1080, 1080, face_x=960.0, face_y=540.0)
        # Face at center of 1920x1080 should produce centered square crop
        expected_crop_x = 960 - result.crop_width // 2
        assert result.crop_x == expected_crop_x
        assert result.crop_y == 0  # 1080 crop_height matches source height

    def test_face_none_defaults_to_center(self):
        result_with_none = calculate_crop(1920, 1080, 1080, 1080, face_x=None, face_y=None)
        result_without = calculate_crop(1920, 1080, 1080, 1080)
        assert result_with_none.crop_x == result_without.crop_x
        assert result_with_none.crop_y == result_without.crop_y

    def test_face_at_zero_is_treated_as_valid_coordinate(self):
        # face_x=0.0 is a valid coordinate (left edge), not a sentinel for "no face"
        result = calculate_crop(1920, 1080, 1080, 1080, face_x=0.0, face_y=0.0)
        result_default = calculate_crop(1920, 1080, 1080, 1080)
        # face at x=0 → crop centred on 0, clamped to crop_x=0 (left edge)
        assert result.crop_x == 0
        # face_y=0 → crop centred on 0, clamped to crop_y=0 (top edge)
        assert result.crop_y == 0
        # Results differ from the no-face default (which centres in the frame)
        assert result.crop_x != result_default.crop_x or result.crop_y != result_default.crop_y


class TestBoundaryClamping:
    """Test that crops are clamped so they don't go out of bounds."""

    def test_face_at_left_boundary_no_negative_x(self):
        result = calculate_crop(1920, 1080, 1080, 1920, face_x=50.0, face_y=540.0)
        assert result.crop_x >= 0
        assert result.crop_x + result.crop_width <= 1920

    def test_face_at_right_boundary_no_overflow_x(self):
        result = calculate_crop(1920, 1080, 1080, 1920, face_x=1900.0, face_y=540.0)
        assert result.crop_x >= 0
        assert result.crop_x + result.crop_width <= 1920

    def test_face_at_top_boundary_no_negative_y(self):
        result = calculate_crop(1920, 1080, 1920, 1080, face_x=960.0, face_y=10.0)
        assert result.crop_y >= 0
        assert result.crop_y + result.crop_height <= 1080

    def test_face_at_bottom_boundary_no_overflow_y(self):
        result = calculate_crop(1920, 1080, 1920, 1080, face_x=960.0, face_y=1070.0)
        assert result.crop_y >= 0
        assert result.crop_y + result.crop_height <= 1080

    def test_extreme_face_position_clamped(self):
        result = calculate_crop(1920, 1080, 1080, 1920, face_x=1.0, face_y=1.0)
        assert result.crop_x == 0
        assert result.crop_y >= 0
        assert result.crop_x + result.crop_width <= 1920
        assert result.crop_y + result.crop_height <= 1080


class TestVariantSpecs:
    """Verify all 7 VARIANT_SPECS entries produce valid crops."""

    def test_variant_specs_has_seven_entries(self):
        assert len(VARIANT_SPECS) == 7
        assert set(VARIANT_SPECS.keys()) == {
            "full_frame", "vertical", "square",
            "speaker_a", "speaker_b",
            "square_a", "square_b",
        }

    @pytest.mark.parametrize("variant_type,dims", list(VARIANT_SPECS.items()))
    def test_each_variant_produces_valid_crop(self, variant_type, dims):
        target_w, target_h = dims
        result = calculate_crop(1920, 1080, target_w, target_h)
        assert result.output_width == target_w
        assert result.output_height == target_h
        assert result.crop_x >= 0
        assert result.crop_y >= 0
        assert result.crop_width > 0
        assert result.crop_height > 0
        assert result.crop_x + result.crop_width <= 1920
        assert result.crop_y + result.crop_height <= 1080

    @pytest.mark.parametrize("variant_type,dims", list(VARIANT_SPECS.items()))
    def test_each_variant_with_face_position(self, variant_type, dims):
        target_w, target_h = dims
        result = calculate_crop(1920, 1080, target_w, target_h, face_x=700.0, face_y=400.0)
        assert result.output_width == target_w
        assert result.output_height == target_h
        assert result.crop_x >= 0
        assert result.crop_y >= 0
        assert result.crop_x + result.crop_width <= 1920
        assert result.crop_y + result.crop_height <= 1080


class TestNonStandardSourceDimensions:
    """Test with source dimensions other than 1920x1080."""

    def test_4k_source(self):
        result = calculate_crop(3840, 2160, 1080, 1080)
        assert result.output_width == 1080
        assert result.output_height == 1080
        assert result.crop_x + result.crop_width <= 3840
        assert result.crop_y + result.crop_height <= 2160

    def test_720p_source(self):
        result = calculate_crop(1280, 720, 1080, 1920)
        assert result.output_width == 1080
        assert result.output_height == 1920
        assert result.crop_x >= 0
        assert result.crop_y >= 0
        assert result.crop_x + result.crop_width <= 1280
        assert result.crop_y + result.crop_height <= 720

    def test_portrait_source(self):
        result = calculate_crop(1080, 1920, 1920, 1080)
        assert result.output_width == 1920
        assert result.output_height == 1080
        assert result.crop_x >= 0
        assert result.crop_y >= 0
        assert result.crop_x + result.crop_width <= 1080
        assert result.crop_y + result.crop_height <= 1920

    def test_ultrawide_source(self):
        result = calculate_crop(2560, 1080, 1080, 1080)
        assert result.output_width == 1080
        assert result.output_height == 1080
        assert result.crop_width == 1080
        assert result.crop_height == 1080
        assert result.crop_x + result.crop_width <= 2560

    def test_small_source(self):
        result = calculate_crop(640, 480, 1080, 1080)
        assert result.output_width == 1080
        assert result.output_height == 1080
        assert result.crop_x >= 0
        assert result.crop_y >= 0
        assert result.crop_x + result.crop_width <= 640
        assert result.crop_y + result.crop_height <= 480
