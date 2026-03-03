import uuid
from datetime import UTC, datetime
from sqlalchemy import Column, Text, Boolean, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from backend.database import Base


class Preset(Base):
    __tablename__ = "presets"

    id = Column(Text, primary_key=True, default=lambda: str(uuid.uuid4()))
    brand_id = Column(Text, ForeignKey("brands.id", ondelete="CASCADE"), nullable=False)

    name = Column(Text, nullable=False)
    description = Column(Text)
    settings = Column(Text, nullable=False)
    is_default = Column(Boolean, default=False)

    created_at = Column(DateTime, default=lambda: datetime.now(UTC))
    updated_at = Column(DateTime, default=lambda: datetime.now(UTC), onupdate=lambda: datetime.now(UTC))

    # Relationships
    brand = relationship("Brand", back_populates="presets")