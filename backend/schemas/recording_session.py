from datetime import datetime
from typing import Optional, List, Literal
from pydantic import BaseModel, Field, ConfigDict
from backend.schemas.video import VideoResponse


class RecordingSessionCreate(BaseModel):
    project_id:    str
    name:          Optional[str] = None
    speaker_count: int = Field(default=1, ge=1)
    session_type:  Literal["single", "multi_cam", "zoom_gallery"] = "single"


class RecordingSessionResponse(BaseModel):
    id:            str
    project_id:    str
    name:          Optional[str]
    speaker_count: int
    session_type:  str
    status:        str
    source_videos: List[VideoResponse] = []
    created_at:    datetime
    updated_at:    Optional[datetime] = None
    model_config = ConfigDict(from_attributes=True)
