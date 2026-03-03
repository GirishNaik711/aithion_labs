from datetime import UTC, datetime
from uuid import uuid4
from sqlalchemy import Column, Text, Integer, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from backend.database import Base


class RecordingSession(Base):
    __tablename__ = "recording_sessions"

    id            = Column(Text, primary_key=True, default=lambda: str(uuid4()))
    project_id    = Column(Text, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    name          = Column(Text, nullable=True)
    speaker_count = Column(Integer, default=1)
    session_type  = Column(Text, default="single")   # "single"|"multi_cam"|"zoom_gallery"
    status        = Column(Text, default="pending")   # "pending"|"processing"|"complete"|"failed"
    created_at    = Column(DateTime, default=lambda: datetime.now(UTC))
    updated_at    = Column(DateTime, default=lambda: datetime.now(UTC), onupdate=lambda: datetime.now(UTC))

    project       = relationship("Project", back_populates="recording_sessions")
    source_videos = relationship("SourceVideo", back_populates="recording_session")
    # NOTE: no cascade delete-orphan — deleting a session should NOT delete source videos
