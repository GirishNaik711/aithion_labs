from pydantic import BaseModel, ConfigDict
from typing import Optional
from datetime import datetime


class PresetCreate(BaseModel):
    name: str
    description: Optional[str] = None
    settings: str  # JSON string
    is_default: bool = False


class PresetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    brand_id: str
    name: str
    description: Optional[str]
    settings: str
    is_default: bool
    created_at: datetime