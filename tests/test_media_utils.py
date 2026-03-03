import asyncio
import json
import pytest
from unittest.mock import AsyncMock, patch

from backend.nca.media_utils import get_media_metadata
from backend.nca.ffmpeg_wrapper import FFmpegWrapper


SAMPLE_FFPROBE_OUTPUT = json.dumps({
    "format": {
        "filename": "/videos/test.mp4",
        "duration": "125.500000",
        "size": "52428800",
        "format_name": "mov,mp4,m4a,3gp,3g2,mj2",
    },
    "streams": [
        {
            "index": 0,
            "codec_type": "video",
            "codec_name": "h264",
            "width": 1920,
            "height": 1080,
            "r_frame_rate": "30/1",
            "display_aspect_ratio": "16:9",
        },
        {
            "index": 1,
            "codec_type": "audio",
            "codec_name": "aac",
            "sample_rate": "48000",
            "channels": 2,
        },
    ],
})


SAMPLE_FFPROBE_24FPS = json.dumps({
    "format": {
        "duration": "60.000000",
        "size": "10000000",
    },
    "streams": [
        {
            "index": 0,
            "codec_type": "video",
            "codec_name": "hevc",
            "width": 3840,
            "height": 2160,
            "r_frame_rate": "24000/1001",
        },
    ],
})


def _run(coro):
    """Run an async coroutine synchronously for testing."""
    return asyncio.run(coro)


class TestGetMediaMetadata:
    """Test get_media_metadata() parses ffprobe JSON correctly."""

    def test_parses_width_height(self):
        with patch.object(FFmpegWrapper, "run_ffprobe", new_callable=AsyncMock, return_value=SAMPLE_FFPROBE_OUTPUT):
            result = _run(get_media_metadata("/videos/test.mp4"))
        assert result["width"] == 1920
        assert result["height"] == 1080

    def test_parses_duration(self):
        with patch.object(FFmpegWrapper, "run_ffprobe", new_callable=AsyncMock, return_value=SAMPLE_FFPROBE_OUTPUT):
            result = _run(get_media_metadata("/videos/test.mp4"))
        assert result["duration"] == 125.5

    def test_parses_fps(self):
        with patch.object(FFmpegWrapper, "run_ffprobe", new_callable=AsyncMock, return_value=SAMPLE_FFPROBE_OUTPUT):
            result = _run(get_media_metadata("/videos/test.mp4"))
        assert result["fps"] == 30.0

    def test_parses_codec(self):
        with patch.object(FFmpegWrapper, "run_ffprobe", new_callable=AsyncMock, return_value=SAMPLE_FFPROBE_OUTPUT):
            result = _run(get_media_metadata("/videos/test.mp4"))
        assert result["codec"] == "h264"

    def test_parses_file_size(self):
        with patch.object(FFmpegWrapper, "run_ffprobe", new_callable=AsyncMock, return_value=SAMPLE_FFPROBE_OUTPUT):
            result = _run(get_media_metadata("/videos/test.mp4"))
        assert result["file_size"] == 52428800

    def test_parses_aspect_ratio(self):
        with patch.object(FFmpegWrapper, "run_ffprobe", new_callable=AsyncMock, return_value=SAMPLE_FFPROBE_OUTPUT):
            result = _run(get_media_metadata("/videos/test.mp4"))
        assert result["aspect_ratio"] == "16:9"

    def test_all_fields_returned(self):
        with patch.object(FFmpegWrapper, "run_ffprobe", new_callable=AsyncMock, return_value=SAMPLE_FFPROBE_OUTPUT):
            result = _run(get_media_metadata("/videos/test.mp4"))
        expected_keys = {"width", "height", "duration", "fps", "codec", "file_size", "aspect_ratio"}
        assert set(result.keys()) == expected_keys

    def test_fractional_fps(self):
        with patch.object(FFmpegWrapper, "run_ffprobe", new_callable=AsyncMock, return_value=SAMPLE_FFPROBE_24FPS):
            result = _run(get_media_metadata("/videos/test.mp4"))
        assert result["fps"] == 23.98
        assert result["codec"] == "hevc"
        assert result["width"] == 3840
        assert result["height"] == 2160


class TestGetMediaMetadataMalformed:
    """Test with missing or malformed ffprobe output."""

    def test_missing_video_stream(self):
        output = json.dumps({
            "format": {"duration": "10.0", "size": "1000"},
            "streams": [
                {"index": 0, "codec_type": "audio", "codec_name": "aac"},
            ],
        })
        with patch.object(FFmpegWrapper, "run_ffprobe", new_callable=AsyncMock, return_value=output):
            result = _run(get_media_metadata("/videos/audio_only.mp4"))
        assert result["width"] is None
        assert result["height"] is None
        assert result["fps"] is None
        assert result["codec"] is None
        assert result["aspect_ratio"] is None
        assert result["duration"] == 10.0

    def test_empty_streams(self):
        output = json.dumps({
            "format": {"duration": "5.0", "size": "500"},
            "streams": [],
        })
        with patch.object(FFmpegWrapper, "run_ffprobe", new_callable=AsyncMock, return_value=output):
            result = _run(get_media_metadata("/videos/empty.mp4"))
        assert result["width"] is None
        assert result["height"] is None
        assert result["fps"] is None
        assert result["codec"] is None

    def test_missing_format_fields(self):
        output = json.dumps({
            "format": {},
            "streams": [
                {
                    "index": 0,
                    "codec_type": "video",
                    "codec_name": "h264",
                    "width": 1280,
                    "height": 720,
                    "r_frame_rate": "25/1",
                },
            ],
        })
        with patch.object(FFmpegWrapper, "run_ffprobe", new_callable=AsyncMock, return_value=output):
            result = _run(get_media_metadata("/videos/test.mp4"))
        assert result["duration"] == 0.0
        assert result["file_size"] == 0
        assert result["width"] == 1280
        assert result["height"] == 720

    def test_missing_r_frame_rate(self):
        output = json.dumps({
            "format": {"duration": "10.0", "size": "1000"},
            "streams": [
                {
                    "index": 0,
                    "codec_type": "video",
                    "codec_name": "vp9",
                    "width": 1920,
                    "height": 1080,
                },
            ],
        })
        with patch.object(FFmpegWrapper, "run_ffprobe", new_callable=AsyncMock, return_value=output):
            result = _run(get_media_metadata("/videos/test.mp4"))
        # Missing r_frame_rate defaults to "0/1" which is 0.0 fps
        assert result["fps"] == 0.0

    def test_malformed_r_frame_rate(self):
        output = json.dumps({
            "format": {"duration": "10.0", "size": "1000"},
            "streams": [
                {
                    "index": 0,
                    "codec_type": "video",
                    "codec_name": "h264",
                    "width": 1920,
                    "height": 1080,
                    "r_frame_rate": "invalid",
                },
            ],
        })
        with patch.object(FFmpegWrapper, "run_ffprobe", new_callable=AsyncMock, return_value=output):
            result = _run(get_media_metadata("/videos/test.mp4"))
        assert result["fps"] is None

    def test_zero_denominator_frame_rate(self):
        output = json.dumps({
            "format": {"duration": "10.0", "size": "1000"},
            "streams": [
                {
                    "index": 0,
                    "codec_type": "video",
                    "codec_name": "h264",
                    "width": 1920,
                    "height": 1080,
                    "r_frame_rate": "30/0",
                },
            ],
        })
        with patch.object(FFmpegWrapper, "run_ffprobe", new_callable=AsyncMock, return_value=output):
            result = _run(get_media_metadata("/videos/test.mp4"))
        assert result["fps"] is None

    def test_invalid_json_raises(self):
        with patch.object(FFmpegWrapper, "run_ffprobe", new_callable=AsyncMock, return_value="not json"):
            with pytest.raises(json.JSONDecodeError):
                _run(get_media_metadata("/videos/test.mp4"))

    def test_no_format_key(self):
        output = json.dumps({
            "streams": [
                {
                    "index": 0,
                    "codec_type": "video",
                    "codec_name": "h264",
                    "width": 1920,
                    "height": 1080,
                    "r_frame_rate": "30/1",
                },
            ],
        })
        with patch.object(FFmpegWrapper, "run_ffprobe", new_callable=AsyncMock, return_value=output):
            result = _run(get_media_metadata("/videos/test.mp4"))
        assert result["duration"] == 0.0
        assert result["file_size"] == 0
        assert result["width"] == 1920
