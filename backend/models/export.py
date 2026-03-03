import uuid
from datetime import UTC, datetime
from sqlalchemy import Column, Text, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from backend.database import Base


class Export(Base):
    __tablename__ = "exports"

    id = Column(Text, primary_key=True, default=lambda: str(uuid.uuid4()))
    source_video_id = Column(Text, ForeignKey("source_videos.id", ondelete="CASCADE"), nullable=False)

    export_type = Column(Text, nullable=False)
    output_path = Column(Text, nullable=False)

    fcpxml_path = Column(Text)
    included_variants = Column(Text)

    status = Column(Text, default="pending")

    created_at = Column(DateTime, default=lambda: datetime.now(UTC))

    # Relationships
    source_video = relationship("SourceVideo", back_populates="exports")