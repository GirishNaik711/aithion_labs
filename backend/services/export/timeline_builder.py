#backend/services/export/timeline_builder.py
import os
import logging
from typing import Dict, List
from dataclasses import dataclass
from sqlalchemy.orm import Session

from backend.models.source_video import SourceVideo
from backend.models.clip import Clip
from backend.models.clip_variant import ClipVariant
from backend.services.export.fcpxml_generator import FCPXMLGenerator

logger = logging.getLogger(__name__)

TRACK_ORDER = [
    ("Full Frame", "full_frame"),
    ("Vertical", "vertical"),
    ("Square", "square"),
    ("Speaker A", "speaker_a"),
    ("Speaker B", "speaker_b"),
    ("Square A", "square_a"),
    ("Square B", "square_b"),
]


@dataclass
class FCPXMLClip:
    name: str
    start_time: float
    duration: float
    file_path: str
    variant_type: str
    width: int
    height: int
    fps: float


class TimelineBuilder:
    def __init__(self, db: Session):
        self.db = db

    def build_tracks(self, source_video_id: str) -> Dict[str, List[FCPXMLClip]]:
        """Build track dict from rendered clip variants."""
        video = self.db.query(SourceVideo).filter(
            SourceVideo.id == source_video_id
        ).first()

        if not video:
            raise ValueError(f"Source video {source_video_id} not found")

        # Query ALL clips that aren't rejected or pending
        clips = self.db.query(Clip).filter(
            Clip.source_video_id == source_video_id,
            Clip.status.notin_(["rejected", "pending"]),
        ).order_by(Clip.start_time).all()

        logger.info(f"Building FCPXML tracks: {len(clips)} clips found")

        tracks = {}

        # Standard tracks in defined order
        for track_name, variant_type in TRACK_ORDER:
            track_clips = self._build_track_clips(clips, variant_type, video)
            if track_clips:
                tracks[track_name] = track_clips
                logger.info(f"Track '{track_name}': {len(track_clips)} clips")

        # Dynamic N-speaker tracks: discover speaker_N_vertical / speaker_N_square types
        clip_ids = [c.id for c in clips]
        if clip_ids:
            all_variant_types = (
                self.db.query(ClipVariant.variant_type)
                .filter(
                    ClipVariant.clip_id.in_(clip_ids),
                    ClipVariant.variant_type.notin_([vt for _, vt in TRACK_ORDER]),
                )
                .distinct()
                .all()
            )
            speaker_types = sorted([row[0] for row in all_variant_types])
            for vtype in speaker_types:
                track_name = vtype.replace("_", " ").title()
                track_clips = self._build_track_clips(clips, vtype, video)
                if track_clips:
                    tracks[track_name] = track_clips
                    logger.info(f"Track '{track_name}' (N-speaker): {len(track_clips)} clips")

        return tracks

    def _build_track_clips(self, clips, variant_type: str, video) -> List[FCPXMLClip]:
        """Build FCPXMLClip list for a given variant type across all clips."""
        track_clips = []
        for clip in clips:
            variant = self.db.query(ClipVariant).filter(
                ClipVariant.clip_id == clip.id,
                ClipVariant.variant_type == variant_type,
            ).order_by(ClipVariant.version.desc()).first()

            if not variant:
                continue

            file_path = variant.captioned_clip_path or variant.raw_clip_path
            if not file_path:
                continue

            fcpxml_clip = FCPXMLClip(
                name=f"Clip_{clip.start_time:.1f}s_{variant_type}",
                start_time=clip.start_time,
                duration=clip.duration or (clip.end_time - clip.start_time),
                file_path=os.path.abspath(file_path),
                variant_type=variant_type,
                width=variant.output_width or 1920,
                height=variant.output_height or 1080,
                fps=video.fps or 30.0,
            )
            track_clips.append(fcpxml_clip)
        return track_clips

    def generate_fcpxml(self, source_video_id: str, output_path: str) -> str:
        """Build tracks and generate FCPXML file."""
        video = self.db.query(SourceVideo).filter(
            SourceVideo.id == source_video_id
        ).first()

        tracks = self.build_tracks(source_video_id)

        fps = video.fps or 30.0
        generator = FCPXMLGenerator(fps=fps)
        project_name = video.filename.rsplit(".", 1)[0] if video.filename else "Aithon Export"

        if not tracks:
            logger.warning("No rendered variants found — generating empty FCPXML")

        output = generator.generate(project_name, tracks, output_path)
        logger.info(f"FCPXML generated: {output_path} with {len(tracks)} tracks")
        return output

    def generate_session_fcpxml(self, session_id: str, output_path: str) -> str:
        """Build tracks from all clip variants in a recording session and generate FCPXML."""
        from backend.models.recording_session import RecordingSession

        session = self.db.query(RecordingSession).filter(
            RecordingSession.id == session_id
        ).first()
        if not session:
            raise ValueError(f"Recording session {session_id} not found")

        # Query rendered ClipVariants through Clips -> SourceVideo where session_id matches
        variants = (
            self.db.query(ClipVariant)
            .join(Clip, ClipVariant.clip_id == Clip.id)
            .join(SourceVideo, Clip.source_video_id == SourceVideo.id)
            .filter(
                SourceVideo.session_id == session_id,
                ClipVariant.status == "rendered",
                Clip.status.notin_(["rejected", "pending"]),
            )
            .all()
        )

        # Group by variant_type
        variant_groups = {}
        for v in variants:
            variant_groups.setdefault(v.variant_type, []).append(v)

        # Build tracks: standard variants first, then speaker tracks sorted
        tracks = {}

        # Standard variants in defined order (derived from TRACK_ORDER)
        standard_order = [vtype for _, vtype in TRACK_ORDER]
        for vtype in standard_order:
            if vtype in variant_groups:
                track_name = vtype.replace("_", " ").title()
                tracks[track_name] = self._variants_to_fcpxml_clips(variant_groups.pop(vtype), session)

        # Remaining speaker tracks (e.g. speaker_1_vertical, speaker_2_square) sorted
        for vtype in sorted(variant_groups.keys()):
            track_name = vtype.replace("_", " ").title()
            tracks[track_name] = self._variants_to_fcpxml_clips(variant_groups[vtype], session)

        # Determine FPS from first source video
        fps = 30.0
        if session.source_videos:
            fps = session.source_videos[0].fps or 30.0

        generator = FCPXMLGenerator(fps=fps)
        project_name = session.name or f"Session_{session_id[:8]}"

        output = generator.generate(project_name, tracks, output_path)
        logger.info(f"Session FCPXML generated: {output_path} with {len(tracks)} tracks")
        return output

    def _variants_to_fcpxml_clips(self, variants: list, session) -> list:
        """Convert a list of ClipVariant records to FCPXMLClip objects."""
        fcpxml_clips = []
        for v in sorted(variants, key=lambda x: x.clip.start_time if x.clip else 0):
            file_path = v.captioned_clip_path or v.raw_clip_path
            if not file_path:
                continue
            clip = v.clip
            if not clip:
                continue
            fps = 30.0
            if clip.source_video and clip.source_video.fps:
                fps = clip.source_video.fps
            fcpxml_clips.append(FCPXMLClip(
                name=f"Clip_{clip.start_time:.1f}s_{v.variant_type}",
                start_time=clip.start_time,
                duration=clip.duration or (clip.end_time - clip.start_time),
                file_path=os.path.abspath(file_path),
                variant_type=v.variant_type,
                width=v.output_width or 1920,
                height=v.output_height or 1080,
                fps=fps,
            ))
        return fcpxml_clips