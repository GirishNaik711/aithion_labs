import uuid
from datetime import UTC, datetime
from sqlalchemy import Column, Text, Integer, REAL, DateTime, ForeignKey
from backend.database import Base


class APIUsage(Base):
    __tablename__ = "api_usage"

    id = Column(Text, primary_key=True, default=lambda: str(uuid.uuid4()))

    provider = Column(Text, nullable=False)
    service = Column(Text, nullable=False)
    model = Column(Text)

    tokens_input = Column(Integer, default=0)
    tokens_output = Column(Integer, default=0)
    estimated_cost = Column(REAL, default=0.0)

    source_video_id = Column(Text, ForeignKey("source_videos.id"))
    clip_id = Column(Text, ForeignKey("clips.id"))

    created_at = Column(DateTime, default=lambda: datetime.now(UTC))