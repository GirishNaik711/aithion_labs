from pydantic import BaseModel
from typing import Optional, List, Dict, Any
from datetime import datetime


class WorkflowResponse(BaseModel):
    workflow_id: str
    current_stage: str
    status: str
    started_at: Optional[str]
    completed_at: Optional[str]
    steps: List[dict]


class ReviewSubmission(BaseModel):
    action: str  # "approve", "reject", "edit"
    data: Optional[Dict[str, Any]] = None


class NavigateBackRequest(BaseModel):
    target_stage: str  # Must be a completed human review stage


class ReturnFromNavigationRequest(BaseModel):
    rerun_downstream: bool  # True = re-run auto stages, False = skip