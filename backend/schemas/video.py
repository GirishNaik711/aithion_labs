from pydantic import BaseModel, ConfigDict
from typing import Optional
from datetime import datetime


class WorkflowBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    current_stage: Optional[str] = None
    status: Optional[str] = None


class VideoResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    project_id: str
    filename: str
    file_path: str
    file_size: Optional[int]
    width: Optional[int]
    height: Optional[int]
    duration: Optional[float]
    fps: Optional[float]
    codec: Optional[str]
    aspect_ratio: Optional[str]
    transcript_text: Optional[str]
    transcript_language: Optional[str]
    status: str
    session_id: Optional[str] = None
    camera_role: Optional[str] = None
    speaker_label: Optional[str] = None
    is_multi_speaker: bool = False
    workflow: Optional[WorkflowBrief] = None
    created_at: datetime