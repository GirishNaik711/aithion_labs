import uuid
from datetime import UTC, datetime
from sqlalchemy import Column, Text, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from backend.database import Base


class Project(Base):
    __tablename__ = "projects"

    id = Column(Text, primary_key=True, default=lambda: str(uuid.uuid4()))
    brand_id = Column(Text, ForeignKey("brands.id", ondelete="CASCADE"), nullable=False)
    name = Column(Text, nullable=False)
    description = Column(Text)
    status = Column(Text, default="active")
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))
    updated_at = Column(DateTime, default=lambda: datetime.now(UTC), onupdate=lambda: datetime.now(UTC))

    # Relationships
    brand = relationship("Brand", back_populates="projects")
    source_videos = relationship("SourceVideo", back_populates="project", cascade="all, delete-orphan")
    recording_sessions = relationship("RecordingSession", back_populates="project", cascade="all, delete-orphan")