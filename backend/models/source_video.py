import uuid
from datetime import UTC, datetime
from sqlalchemy import Column, Text, Integer, REAL, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from backend.database import Base


class SourceVideo(Base):
    __tablename__ = "source_videos"

    id = Column(Text, primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id = Column(Text, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)

    # File information
    filename = Column(Text, nullable=False)
    file_path = Column(Text, nullable=False)
    file_size = Column(Integer)

    # Video metadata
    width = Column(Integer)
    height = Column(Integer)
    duration = Column(REAL)
    fps = Column(REAL)
    codec = Column(Text)
    aspect_ratio = Column(Text)

    # Transcription
    transcript_text = Column(Text)
    transcript_srt_path = Column(Text)
    transcript_language = Column(Text)

    # Recording session / multi-source
    session_id    = Column(Text, ForeignKey("recording_sessions.id", ondelete="SET NULL"), nullable=True)
    camera_role   = Column(Text, nullable=True)    # "speaker_1"|"speaker_2"|"wide"|"combined"
    speaker_label = Column(Text, nullable=True)    # human label e.g. "John"
    is_multi_speaker = Column(Integer, default=0)  # SQLite boolean: 1 = N-speaker mode (Zoom calls)

    # Processing status
    status = Column(Text, default="pending")
    error_message = Column(Text)

    created_at = Column(DateTime, default=lambda: datetime.now(UTC))
    updated_at = Column(DateTime, default=lambda: datetime.now(UTC), onupdate=lambda: datetime.now(UTC))

    # Relationships
    project = relationship("Project", back_populates="source_videos")
    recording_session = relationship("RecordingSession", back_populates="source_videos")
    clips = relationship("Clip", back_populates="source_video", cascade="all, delete-orphan")
    workflow = relationship("Workflow", back_populates="source_video", uselist=False, cascade="all, delete-orphan")
    exports = relationship("Export", back_populates="source_video", cascade="all, delete-orphan")