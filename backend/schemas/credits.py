from pydantic import BaseModel, ConfigDict
from typing import Optional, List
from datetime import datetime


class CreditUsageResponse(BaseModel):
    total_cost: float
    total_tokens_input: int
    total_tokens_output: int
    entry_count: int


class CreditUsageDetailResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    provider: str
    service: str
    model: Optional[str]
    tokens_input: int
    tokens_output: int
    estimated_cost: float
    source_video_id: Optional[str]
    clip_id: Optional[str]
    created_at: datetime


class CreditUsageByProviderResponse(BaseModel):
    provider: str
    total_cost: float
    total_tokens_input: int
    total_tokens_output: int
    count: int