import os
import json
import logging
from sqlalchemy.orm import Session

from backend.models.source_video import SourceVideo
from backend.models.clip import Clip
from backend.models.export import Export
from backend.services.export.timeline_builder import TimelineBuilder

logger = logging.getLogger(__name__)


def create_fcpxml_export(source_video_id: str, db: Session) -> Export:
    """
    Standalone FCPXML export function for use outside the workflow pipeline.
    The workflow processor in processors/export.py handles pipeline usage.
    """
    video = db.query(SourceVideo).filter(SourceVideo.id == source_video_id).first()
    if not video:
        raise ValueError(f"Source video {source_video_id} not found")

    exports_dir = os.path.join(os.path.dirname(video.file_path), "..", "exports")
    os.makedirs(exports_dir, exist_ok=True)

    video_name = video.filename.rsplit(".", 1)[0] if video.filename else "export"
    fcpxml_path = os.path.join(exports_dir, f"{video_name}.fcpxml")

    builder = TimelineBuilder(db)
    builder.generate_fcpxml(source_video_id, fcpxml_path)

    clips = db.query(Clip).filter(
        Clip.source_video_id == source_video_id,
        Clip.status.in_(["rendered", "approved"]),
    ).all()

    variant_types = set()
    for clip in clips:
        for v in clip.variants:
            if v.status == "rendered":
                variant_types.add(v.variant_type)

    export = Export(
        source_video_id=source_video_id,
        export_type="fcpxml",
        output_path=fcpxml_path,
        fcpxml_path=fcpxml_path,
        included_variants=json.dumps(list(variant_types)),
        status="completed",
    )
    db.add(export)
    db.commit()

    logger.info(f"Export complete: {fcpxml_path}")
    return export
