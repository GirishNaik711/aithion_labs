import uuid
from datetime import UTC, datetime
from sqlalchemy import Column, Text, DateTime
from sqlalchemy.orm import relationship
from backend.database import Base


class Brand(Base):
    __tablename__ = "brands"

    id = Column(Text, primary_key=True, default=lambda: str(uuid.uuid4()))
    name = Column(Text, nullable=False)
    description = Column(Text)
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))
    updated_at = Column(DateTime, default=lambda: datetime.now(UTC), onupdate=lambda: datetime.now(UTC))

    
    preferences = relationship("BrandPreference", back_populates="brand", uselist=False, cascade="all, delete-orphan")
    projects = relationship("Project", back_populates="brand", cascade="all, delete-orphan")
    presets = relationship("Preset", back_populates="brand", cascade="all, delete-orphan")