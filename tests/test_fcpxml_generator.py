import os
import tempfile
import xml.etree.ElementTree as ET

import pytest

from backend.services.export.fcpxml_generator import (
    FCPXMLClip,
    FCPXMLGenerator,
    FCPXMLTimeline,
)


@pytest.fixture
def generator():
    return FCPXMLGenerator(fps=30.0)


@pytest.fixture
def sample_clips():
    return [
        FCPXMLClip(
            name="Clip 1",
            start_time=0.0,
            duration=25.5,
            file_path="/videos/clip1.mp4",
            variant_type="full_frame",
            width=1920,
            height=1080,
            fps=30.0,
        ),
        FCPXMLClip(
            name="Clip 2",
            start_time=25.5,
            duration=15.0,
            file_path="/videos/clip2.mp4",
            variant_type="full_frame",
            width=1920,
            height=1080,
            fps=30.0,
        ),
    ]


@pytest.fixture
def sample_vertical_clips():
    return [
        FCPXMLClip(
            name="Vertical 1",
            start_time=0.0,
            duration=20.0,
            file_path="/videos/vert1.mp4",
            variant_type="vertical",
            width=1080,
            height=1920,
            fps=30.0,
        ),
    ]


@pytest.fixture
def multi_track_tracks(sample_clips, sample_vertical_clips):
    return {
        "Full Frame": sample_clips,
        "Vertical": sample_vertical_clips,
    }


def _generate_and_parse(generator, project_name, tracks):
    """Helper: generate FCPXML to temp file, parse and return root Element."""
    with tempfile.NamedTemporaryFile(suffix=".fcpxml", delete=False, mode="w") as f:
        output_path = f.name
    try:
        generator.generate(project_name, tracks, output_path)
        tree = ET.parse(output_path)
        return tree.getroot()
    finally:
        os.unlink(output_path)


class TestFCPXMLValidity:
    """Test that generated FCPXML is well-formed and parseable."""

    def test_generates_parseable_xml(self, generator, sample_clips):
        root = _generate_and_parse(generator, "Test", {"Main": sample_clips})
        assert root is not None

    def test_root_element_is_fcpxml(self, generator, sample_clips):
        root = _generate_and_parse(generator, "Test", {"Main": sample_clips})
        assert root.tag == "fcpxml"

    def test_version_is_1_11(self, generator, sample_clips):
        root = _generate_and_parse(generator, "Test", {"Main": sample_clips})
        assert root.get("version") == "1.11"


class TestFCPXMLResources:
    """Test the resources section contains format definitions."""

    def test_resources_section_exists(self, generator, sample_clips):
        root = _generate_and_parse(generator, "Test", {"Main": sample_clips})
        resources = root.find("resources")
        assert resources is not None

    def test_format_definitions_present(self, generator, sample_clips):
        root = _generate_and_parse(generator, "Test", {"Main": sample_clips})
        resources = root.find("resources")
        formats = resources.findall("format")
        assert len(formats) >= 1

    def test_format_has_required_attributes(self, generator, sample_clips):
        root = _generate_and_parse(generator, "Test", {"Main": sample_clips})
        resources = root.find("resources")
        fmt = resources.find("format")
        assert fmt.get("id") is not None
        assert fmt.get("width") is not None
        assert fmt.get("height") is not None
        assert fmt.get("frameDuration") is not None

    def test_asset_definitions_present(self, generator, sample_clips):
        root = _generate_and_parse(generator, "Test", {"Main": sample_clips})
        resources = root.find("resources")
        assets = resources.findall("asset")
        assert len(assets) == 2  # Two unique clips

    def test_multiple_formats_for_different_dimensions(self, generator, multi_track_tracks):
        root = _generate_and_parse(generator, "Test", multi_track_tracks)
        resources = root.find("resources")
        formats = resources.findall("format")
        # 1920x1080 and 1080x1920 are different formats
        assert len(formats) == 2


class TestFCPXMLStructure:
    """Test library/event/project/sequence structure exists."""

    def test_library_exists(self, generator, sample_clips):
        root = _generate_and_parse(generator, "TestProject", {"Main": sample_clips})
        library = root.find("library")
        assert library is not None

    def test_event_exists_with_name(self, generator, sample_clips):
        root = _generate_and_parse(generator, "TestProject", {"Main": sample_clips})
        event = root.find("library/event")
        assert event is not None
        assert event.get("name") == "TestProject"

    def test_project_exists_with_name(self, generator, sample_clips):
        root = _generate_and_parse(generator, "TestProject", {"Main": sample_clips})
        project = root.find("library/event/project")
        assert project is not None
        assert project.get("name") == "TestProject"

    def test_sequence_exists(self, generator, sample_clips):
        root = _generate_and_parse(generator, "TestProject", {"Main": sample_clips})
        sequence = root.find("library/event/project/sequence")
        assert sequence is not None

    def test_sequence_has_format_reference(self, generator, sample_clips):
        root = _generate_and_parse(generator, "TestProject", {"Main": sample_clips})
        sequence = root.find("library/event/project/sequence")
        assert sequence.get("format") is not None

    def test_spine_exists(self, generator, sample_clips):
        root = _generate_and_parse(generator, "TestProject", {"Main": sample_clips})
        spine = root.find("library/event/project/sequence/spine")
        assert spine is not None


class TestMultiTrackTimeline:
    """Test multi-track timeline has correct track count matching input clips."""

    def test_single_track_clips_on_spine(self, generator, sample_clips):
        root = _generate_and_parse(generator, "Test", {"Main": sample_clips})
        spine = root.find("library/event/project/sequence/spine")
        # Primary track clips are asset-clip elements on the spine
        asset_clips = spine.findall("asset-clip")
        assert len(asset_clips) == 2

    def test_multi_track_has_secondary_lane(self, generator, multi_track_tracks):
        root = _generate_and_parse(generator, "Test", multi_track_tracks)
        spine = root.find("library/event/project/sequence/spine")
        # Primary track: 2 asset-clips, secondary track: 1 clip element with lane
        all_children = list(spine)
        # Should have primary clips + secondary lane clips
        clips_with_lane = [c for c in all_children if c.get("lane") is not None]
        assert len(clips_with_lane) == 1  # One vertical clip in secondary lane

    def test_three_tracks(self, generator):
        clips_a = [FCPXMLClip("A1", 0, 10, "/a1.mp4", "full_frame", 1920, 1080)]
        clips_b = [FCPXMLClip("B1", 0, 10, "/b1.mp4", "vertical", 1080, 1920)]
        clips_c = [FCPXMLClip("C1", 0, 10, "/c1.mp4", "square", 1080, 1080)]
        tracks = {"Track A": clips_a, "Track B": clips_b, "Track C": clips_c}

        root = _generate_and_parse(generator, "Test", tracks)
        spine = root.find("library/event/project/sequence/spine")
        all_children = list(spine)
        clips_with_lane = [c for c in all_children if c.get("lane") is not None]
        # Two secondary lanes (Track B lane=1, Track C lane=2)
        assert len(clips_with_lane) == 2
        lanes = sorted([c.get("lane") for c in clips_with_lane])
        assert lanes == ["1", "2"]


class TestTimeFormat:
    """Test time format uses millisecond rational format."""

    def test_seconds_to_time_format(self, generator):
        result = generator._seconds_to_time(25.5)
        assert result == "25500/1000s"

    def test_seconds_to_time_whole_seconds(self, generator):
        result = generator._seconds_to_time(10.0)
        assert result == "10000/1000s"

    def test_seconds_to_time_zero(self, generator):
        result = generator._seconds_to_time(0.0)
        assert result == "0/1000s"

    def test_seconds_to_time_fractional(self, generator):
        result = generator._seconds_to_time(1.234)
        assert result == "1234/1000s"

    def test_clip_duration_in_xml_uses_rational_format(self, generator, sample_clips):
        root = _generate_and_parse(generator, "Test", {"Main": sample_clips})
        spine = root.find("library/event/project/sequence/spine")
        clip = spine.find("asset-clip")
        duration = clip.get("duration")
        # Should match millisecond rational format
        assert "/1000s" in duration


class TestFPSToDuration:
    """Test FPS to frame duration mapping for common rates."""

    def test_24_fps(self):
        gen = FCPXMLGenerator(fps=24.0)
        assert gen._fps_to_duration(24.0) == "100/2400s"

    def test_25_fps(self):
        gen = FCPXMLGenerator(fps=25.0)
        assert gen._fps_to_duration(25.0) == "100/2500s"

    def test_30_fps(self):
        gen = FCPXMLGenerator(fps=30.0)
        assert gen._fps_to_duration(30.0) == "100/3000s"

    def test_60_fps(self):
        gen = FCPXMLGenerator(fps=60.0)
        assert gen._fps_to_duration(60.0) == "100/6000s"

    def test_23_976_fps(self):
        gen = FCPXMLGenerator(fps=23.976)
        assert gen._fps_to_duration(23.976) == "1001/24000s"

    def test_29_97_fps(self):
        gen = FCPXMLGenerator(fps=29.97)
        assert gen._fps_to_duration(29.97) == "1001/30000s"

    def test_59_94_fps(self):
        gen = FCPXMLGenerator(fps=59.94)
        assert gen._fps_to_duration(59.94) == "1001/60000s"

    def test_50_fps(self):
        gen = FCPXMLGenerator(fps=50.0)
        assert gen._fps_to_duration(50.0) == "100/5000s"

    def test_unknown_fps_uses_closest_match(self):
        gen = FCPXMLGenerator(fps=31.0)
        # 31 is closest to 30.0
        assert gen._fps_to_duration(31.0) == "100/3000s"


class TestEmptyTracks:
    """Edge case: empty tracks input."""

    def test_empty_tracks_generates_valid_xml(self, generator):
        root = _generate_and_parse(generator, "Empty", {})
        assert root.tag == "fcpxml"
        assert root.get("version") == "1.11"

    def test_empty_clips_in_track(self, generator):
        root = _generate_and_parse(generator, "Empty", {"Main": []})
        assert root.tag == "fcpxml"
