from pydantic import BaseModel, ConfigDict
from typing import Optional, List
from datetime import datetime


class BrandCreate(BaseModel):
    name: str
    description: Optional[str] = None


class BrandUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None


class BrandResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    description: Optional[str]
    created_at: datetime
    updated_at: datetime


class BrandPreferenceUpdate(BaseModel):
    tone: Optional[str] = None
    target_audience: Optional[str] = None
    voice_guidelines: Optional[str] = None
    caption_font: Optional[str] = None
    caption_color: Optional[str] = None
    caption_background_color: Optional[str] = None
    caption_position: Optional[str] = None
    caption_size: Optional[int] = None
    default_aspect_ratios: Optional[str] = None
    default_clip_duration_min: Optional[int] = None
    default_clip_duration_max: Optional[int] = None


class BrandPreferenceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    brand_id: str
    tone: Optional[str]
    target_audience: Optional[str]
    voice_guidelines: Optional[str]
    caption_font: Optional[str]
    caption_color: Optional[str]
    caption_background_color: Optional[str]
    caption_position: Optional[str]
    caption_size: Optional[int]
    default_aspect_ratios: Optional[str]
    default_clip_duration_min: Optional[int]
    default_clip_duration_max: Optional[int]