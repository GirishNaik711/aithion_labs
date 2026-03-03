import uuid
from datetime import datetime
from sqlalchemy import Column, Text, Integer, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from backend.database import Base


class ClipVariant(Base):
    __tablename__ = "clip_variants"

    id = Column(Text, primary_key=True, default=lambda: str(uuid.uuid4()))
    clip_id = Column(Text, ForeignKey("clips.id", ondelete="CASCADE"), nullable=False)

    # Variant definition
    variant_type = Column(Text, nullable=False)
    aspect_ratio = Column(Text, nullable=False)

    # Version tracking
    version = Column(Integer, default=1)

    # Crop parameters
    crop_x = Column(Integer)
    crop_y = Column(Integer)
    crop_width = Column(Integer)
    crop_height = Column(Integer)
    output_width = Column(Integer)
    output_height = Column(Integer)

    # File paths
    raw_clip_path = Column(Text)
    captioned_clip_path = Column(Text)
    thumbnail_path = Column(Text)

    # Status
    status = Column(Text, default="pending")

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    clip = relationship("Clip", back_populates="variants")