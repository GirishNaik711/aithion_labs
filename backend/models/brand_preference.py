import uuid
from datetime import UTC, datetime
from sqlalchemy import Column, Text, Integer, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from backend.database import Base


class BrandPreference(Base):
    __tablename__ = "brand_preferences"

    id = Column(Text, primary_key=True, default=lambda: str(uuid.uuid4()))
    brand_id = Column(Text, ForeignKey("brands.id", ondelete="CASCADE"), nullable=False)

    # Tone and style
    tone = Column(Text, default="professional")
    target_audience = Column(Text)
    voice_guidelines = Column(Text)

    # Caption styling
    caption_font = Column(Text, default="Arial")
    caption_color = Column(Text, default="#FFFFFF")
    caption_background_color = Column(Text, default="#000000")
    caption_position = Column(Text, default="bottom")
    caption_size = Column(Integer, default=48)

    # Output preferences
    default_aspect_ratios = Column(Text, default='["16:9","9:16","1:1"]')
    default_clip_duration_min = Column(Integer, default=15)
    default_clip_duration_max = Column(Integer, default=60)

    created_at = Column(DateTime, default=lambda: datetime.now(UTC))
    updated_at = Column(DateTime, default=lambda: datetime.now(UTC), onupdate=lambda: datetime.now(UTC))

    # Relationships
    brand = relationship("Brand", back_populates="preferences")