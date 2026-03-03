import uuid
from datetime import UTC, datetime
from sqlalchemy import Column, Text, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from backend.database import Base


class Workflow(Base):
    __tablename__ = "workflows"

    id = Column(Text, primary_key=True, default=lambda: str(uuid.uuid4()))
    source_video_id = Column(Text, ForeignKey("source_videos.id", ondelete="CASCADE"), nullable=False)

    current_stage = Column(Text, nullable=False)
    status = Column(Text, default="running")
    return_stage = Column(Text, nullable=True)  # Non-null = in back-navigation mode

    started_at = Column(DateTime, default=lambda: datetime.now(UTC))
    completed_at = Column(DateTime)

    created_at = Column(DateTime, default=lambda: datetime.now(UTC))
    updated_at = Column(DateTime, default=lambda: datetime.now(UTC), onupdate=lambda: datetime.now(UTC))

    # Relationships
    source_video = relationship("SourceVideo", back_populates="workflow")
    steps = relationship("WorkflowStep", back_populates="workflow", cascade="all, delete-orphan")