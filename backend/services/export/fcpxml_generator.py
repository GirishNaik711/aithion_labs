#backend/services/export/fcpxml_generator.py.s
import xml.etree.ElementTree as ET
from xml.dom import minidom
from dataclasses import dataclass, field
from typing import List, Optional
import logging

logger = logging.getLogger(__name__)


@dataclass
class FCPXMLClip:
    name: str
    start_time: float  # seconds
    duration: float  # seconds
    file_path: str
    variant_type: str  # full_frame, vertical, square, speaker_a, speaker_b, square_a, square_b
    width: int
    height: int
    fps: float = 30.0


@dataclass
class FCPXMLTimeline:
    name: str
    clips: List[FCPXMLClip] = field(default_factory=list)
    fps: float = 30.0
    width: int = 1920
    height: int = 1080


class FCPXMLGenerator:
    """
    Generates FCPXML 1.11 compatible files for DaVinci Resolve import.
    Creates multi-track timelines with stacked variants.
    """

    def __init__(self, fps: float = 30.0):
        self.fps = fps
        self.frame_duration = f"{self._fps_to_duration(fps)}"

    def _fps_to_duration(self, fps: float) -> str:
        """Convert FPS to FCPXML time value string (e.g. '1001/30000s')."""
        fps_map = {
            23.976: "1001/24000s",
            24.0: "100/2400s",
            25.0: "100/2500s",
            29.97: "1001/30000s",
            30.0: "100/3000s",
            50.0: "100/5000s",
            59.94: "1001/60000s",
            60.0: "100/6000s",
        }
        # Find closest match
        closest = min(fps_map.keys(), key=lambda x: abs(x - fps))
        return fps_map[closest]

    def _seconds_to_time(self, seconds: float) -> str:
        """Convert seconds to FCPXML rational time (e.g. '3003/1000s')."""
        # Use millisecond precision
        ms = int(round(seconds * 1000))
        return f"{ms}/1000s"

    def generate(
        self,
        project_name: str,
        tracks: dict,  # {"track_name": [FCPXMLClip, ...]}
        output_path: str,
    ) -> str:
        """
        Generate FCPXML file with multi-track timeline.

        tracks dict example:
        {
            "Full Frame": [clip1, clip2],
            "Vertical - Speaker A": [clip1, clip2],
            "Square": [clip1, clip2],
        }
        """
        fcpxml = ET.Element("fcpxml", version="1.11")

        # Resources
        resources = ET.SubElement(fcpxml, "resources")

        # Collect all unique formats and assets
        format_id_counter = 1
        asset_id_counter = 1
        format_registry = {}  # (width, height, fps) -> format_id
        asset_registry = {}  # file_path -> asset_id

        # First pass: register all formats and assets
        for track_name, clips in tracks.items():
            for clip in clips:
                fmt_key = (clip.width, clip.height, clip.fps)
                if fmt_key not in format_registry:
                    fmt_id = f"r{format_id_counter}"
                    format_id_counter += 1
                    format_registry[fmt_key] = fmt_id

                    fmt_elem = ET.SubElement(resources, "format", {
                        "id": fmt_id,
                        "name": f"FFVideoFormat{clip.height}p{int(clip.fps)}",
                        "frameDuration": self._fps_to_duration(clip.fps),
                        "width": str(clip.width),
                        "height": str(clip.height),
                    })

                if clip.file_path not in asset_registry:
                    asset_id = f"a{asset_id_counter}"
                    asset_id_counter += 1
                    asset_registry[clip.file_path] = asset_id

                    fmt_key = (clip.width, clip.height, clip.fps)
                    asset_elem = ET.SubElement(resources, "asset", {
                        "id": asset_id,
                        "name": clip.name,
                        "src": f"file://{clip.file_path}",
                        "start": "0/1s",
                        "duration": self._seconds_to_time(clip.duration),
                        "format": format_registry[fmt_key],
                        "hasVideo": "1",
                        "hasAudio": "1",
                    })

        # Determine primary format (use first track's first clip, or default)
        primary_format = None
        for track_name, clips in tracks.items():
            if clips:
                c = clips[0]
                primary_format = format_registry[(c.width, c.height, c.fps)]
                break

        if not primary_format:
            # Fallback: create a default 1080p format
            primary_format = f"r{format_id_counter}"
            ET.SubElement(resources, "format", {
                "id": primary_format,
                "name": "FFVideoFormat1080p30",
                "frameDuration": "100/3000s",
                "width": "1920",
                "height": "1080",
            })

        # Library > Event > Project > Sequence
        library = ET.SubElement(fcpxml, "library")
        event = ET.SubElement(library, "event", name=project_name)
        project = ET.SubElement(event, "project", name=project_name)

        # Calculate total timeline duration
        total_duration = 0.0
        for track_name, clips in tracks.items():
            track_dur = sum(c.duration for c in clips)
            total_duration = max(total_duration, track_dur)

        sequence = ET.SubElement(project, "sequence", {
            "format": primary_format,
            "duration": self._seconds_to_time(total_duration),
            "tcStart": "0/1s",
            "tcFormat": "NDF",
        })

        spine = ET.SubElement(sequence, "spine")

        # Build tracks
        track_index = 0
        for track_name, clips in tracks.items():
            if track_index == 0:
                # Primary storyline (spine) — first track
                self._add_clips_to_element(spine, clips, asset_registry, track_name)
            else:
                # Secondary storylines (lanes)
                offset = "0/1s"
                for clip in clips:
                    asset_id = asset_registry.get(clip.file_path)
                    if not asset_id:
                        continue

                    clip_elem = ET.SubElement(spine, "clip", {
                        "name": f"{track_name} - {clip.name}",
                        "offset": offset,
                        "duration": self._seconds_to_time(clip.duration),
                        "lane": str(track_index),
                    })

                    ref_elem = ET.SubElement(clip_elem, "asset-clip", {
                        "ref": asset_id,
                        "duration": self._seconds_to_time(clip.duration),
                    })

                    # Advance offset
                    offset_ms = int(round(
                        (float(offset.replace("/1000s", "").replace("0/1", "0")) + clip.duration) * 1000
                    )) if "/1000s" in offset else int(round(clip.duration * 1000))
                    offset = f"{offset_ms}/1000s"

            track_index += 1

        # Write to file
        xml_string = ET.tostring(fcpxml, encoding="unicode")
        pretty = minidom.parseString(xml_string).toprettyxml(indent="  ")

        # Remove extra xml declaration from minidom
        lines = pretty.split("\n")
        if lines[0].startswith("<?xml"):
            lines[0] = '<?xml version="1.0" encoding="UTF-8"?>'
        pretty = "\n".join(lines)

        with open(output_path, "w", encoding="utf-8") as f:
            f.write(pretty)

        logger.info(f"Generated FCPXML: {output_path} ({len(tracks)} tracks)")
        return output_path

    def _add_clips_to_element(self, parent, clips, asset_registry, track_name):
        for clip in clips:
            asset_id = asset_registry.get(clip.file_path)
            if not asset_id:
                continue

            clip_elem = ET.SubElement(parent, "asset-clip", {
                "ref": asset_id,
                "name": f"{track_name} - {clip.name}",
                "duration": self._seconds_to_time(clip.duration),
            })