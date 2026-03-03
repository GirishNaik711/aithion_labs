from pydantic import BaseModel, ConfigDict
from typing import Optional, List
from datetime import datetime


class ClipUpdate(BaseModel):
    hook_edited: Optional[str] = None
    suggested_caption: Optional[str] = None
    suggested_description: Optional[str] = None
    status: Optional[str] = None


class ClipResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    source_video_id: str
    start_time: float
    end_time: float
    duration: Optional[float]
    suggested_hook: Optional[str]
    suggested_caption: Optional[str]
    suggested_description: Optional[str]
    suggested_tags: Optional[str]
    speakers_detected: Optional[int]
    hook_approved: bool
    hook_edited: Optional[str]
    status: str
    created_at: datetime


class ClipExportItem(BaseModel):
    start_time: float
    end_time: float
    duration: Optional[float] = None
    status: str
    suggested_hook: Optional[str] = None
    suggested_caption: Optional[str] = None
    suggested_description: Optional[str] = None
    suggested_tags: Optional[str] = None
    hook_edited: Optional[str] = None
    hook_approved: bool = False
    speakers_detected: Optional[int] = None
    speaker_index: Optional[int] = None


class StageDataExport(BaseModel):
    version: str = "1.0"
    exported_at: str
    video_id: str
    video_filename: Optional[str] = None
    clip_count: int
    clips: List[ClipExportItem]


class StageDataImport(BaseModel):
    clips: List[ClipExportItem]
    match_strategy: str = "timestamp"  # "timestamp" or "replace_all"


class ClipVariantResponse(BaseModel):
    id: str
    clip_id: str
    variant_type: str
    aspect_ratio: str
    version: Optional[int] = 1
    crop_x: Optional[int]
    crop_y: Optional[int]
    crop_width: Optional[int]
    crop_height: Optional[int]
    output_width: Optional[int]
    output_height: Optional[int]
    raw_clip_path: Optional[str]
    captioned_clip_path: Optional[str]
    thumbnail_path: Optional[str]
    status: str

    class Config:
        from_attributes = True