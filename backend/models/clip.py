import uuid
from datetime import UTC, datetime
from sqlalchemy import Column, Text, Integer, REAL, Boolean, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from backend.database import Base


class Clip(Base):
    __tablename__ = "clips"

    id = Column(Text, primary_key=True, default=lambda: str(uuid.uuid4()))
    source_video_id = Column(Text, ForeignKey("source_videos.id", ondelete="CASCADE"), nullable=False)

    # Timing
    start_time = Column(REAL, nullable=False)
    end_time = Column(REAL, nullable=False)
    duration = Column(REAL)

    # AI-generated content
    suggested_hook = Column(Text)
    suggested_caption = Column(Text)
    suggested_description = Column(Text)
    suggested_tags = Column(Text)

    # Speaker detection results
    speakers_detected = Column(Integer, default=1)
    primary_speaker_x = Column(REAL)
    primary_speaker_y = Column(REAL)
    secondary_speaker_x = Column(REAL)
    secondary_speaker_y = Column(REAL)

    # Recording session / multi-source
    session_id    = Column(Text, ForeignKey("recording_sessions.id", ondelete="SET NULL"), nullable=True)
    speaker_index = Column(Integer, nullable=True)   # 1, 2, 3... which speaker in session

    # Human review
    hook_approved = Column(Boolean, default=False)
    hook_edited = Column(Text)

    # Status
    status = Column(Text, default="pending")

    created_at = Column(DateTime, default=lambda: datetime.now(UTC))
    updated_at = Column(DateTime, default=lambda: datetime.now(UTC), onupdate=lambda: datetime.now(UTC))

    # Relationships
    source_video = relationship("SourceVideo", back_populates="clips")
    variants = relationship("ClipVariant", back_populates="clip", cascade="all, delete-orphan")