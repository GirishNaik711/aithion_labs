from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models.source_video import SourceVideo
from backend.services.workflow.engine import WorkflowEngine
from backend.services.workflow.background import start_workflow_background, resume_workflow_background, rerun_stages_background
from backend.schemas.workflow import WorkflowResponse, ReviewSubmission, NavigateBackRequest, ReturnFromNavigationRequest

router = APIRouter(tags=["Workflows"])


@router.post("/api/videos/{video_id}/workflow/start")
def start_workflow(
    video_id: str,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    video = db.query(SourceVideo).filter(SourceVideo.id == video_id).first()
    if not video:
        raise HTTPException(404, "Video not found")

    engine = WorkflowEngine(db)

    existing = engine.get_workflow_by_video(video_id)
    if existing:
        raise HTTPException(409, "Workflow already exists for this video")

    workflow = engine.create_workflow(video_id)
    start_workflow_background(background_tasks, video_id, workflow.id)

    return {"workflow_id": workflow.id, "status": "started"}


@router.get("/api/videos/{video_id}/workflow")
def get_workflow_status(video_id: str, db: Session = Depends(get_db)):
    engine = WorkflowEngine(db)
    workflow = engine.get_workflow_by_video(video_id)
    if not workflow:
        raise HTTPException(404, "Workflow not found")
    return engine.get_workflow_status(workflow)


@router.post("/api/workflows/{workflow_id}/review")
def submit_review(
    workflow_id: str,
    payload: ReviewSubmission,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    engine = WorkflowEngine(db)
    workflow = engine.get_workflow(workflow_id)
    if not workflow:
        raise HTTPException(404, "Workflow not found")

    if workflow.status != "awaiting_review":
        raise HTTPException(400, f"Workflow is not awaiting review (status: {workflow.status})")

    review_data = {
        "action": payload.action,
        **(payload.data or {}),
    }

    engine.submit_review(workflow, review_data)
    resume_workflow_background(background_tasks, workflow_id)

    return {"workflow_id": workflow_id, "status": "resumed"}


@router.post("/api/workflows/{workflow_id}/navigate-back")
def navigate_back(
    workflow_id: str,
    payload: NavigateBackRequest,
    db: Session = Depends(get_db),
):
    engine = WorkflowEngine(db)
    workflow = engine.get_workflow(workflow_id)
    if not workflow:
        raise HTTPException(404, "Workflow not found")

    if workflow.status != "awaiting_review":
        raise HTTPException(400, f"Can only navigate back from awaiting_review status (current: {workflow.status})")

    # Allow re-navigation while already in back-nav mode — engine preserves original return_stage

    try:
        engine.navigate_to_stage(workflow, payload.target_stage)
    except ValueError as e:
        raise HTTPException(400, str(e))

    return {"workflow_id": workflow_id, "navigated_to": payload.target_stage}


@router.post("/api/workflows/{workflow_id}/return-from-navigation")
def return_from_navigation(
    workflow_id: str,
    payload: ReturnFromNavigationRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    engine = WorkflowEngine(db)
    workflow = engine.get_workflow(workflow_id)
    if not workflow:
        raise HTTPException(404, "Workflow not found")

    if workflow.return_stage is None:
        raise HTTPException(400, "Workflow is not in back-navigation mode")

    return_stage = workflow.return_stage

    try:
        stages_to_rerun = engine.return_from_navigation(workflow, payload.rerun_downstream)
    except ValueError as e:
        raise HTTPException(400, str(e))

    # If there are stages to rerun, kick off background processing
    if payload.rerun_downstream and stages_to_rerun:
        rerun_stages_background(
            background_tasks,
            workflow.source_video_id,
            workflow_id,
            return_stage,
        )

    return {
        "workflow_id": workflow_id,
        "rerun_downstream": payload.rerun_downstream,
        "stages_to_rerun": stages_to_rerun,
        "current_stage": workflow.current_stage,
    }


@router.get("/api/workflows/{workflow_id}/pending-review")
def get_pending_review(workflow_id: str, db: Session = Depends(get_db)):
    engine = WorkflowEngine(db)
    workflow = engine.get_workflow(workflow_id)
    if not workflow:
        raise HTTPException(404, "Workflow not found")

    if workflow.status != "awaiting_review":
        return {"pending": False, "current_stage": workflow.current_stage}

    return {
        "pending": True,
        "current_stage": workflow.current_stage,
        "workflow_id": workflow_id,
    }