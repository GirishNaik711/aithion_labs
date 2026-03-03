import uuid
import logging
from datetime import UTC, datetime
from typing import Optional
from sqlalchemy.orm import Session

from backend.models.workflow import Workflow
from backend.models.workflow_step import WorkflowStep
from backend.models.source_video import SourceVideo
from backend.services.workflow.stages import (
    WorkflowStage, get_stage_definition, get_next_stage, is_human_stage,
    HUMAN_REVIEW_STAGES, get_stage_index, get_stages_between, get_auto_stages_between,
    STAGE_PIPELINE,
)

logger = logging.getLogger(__name__)


class WorkflowEngine:
    def __init__(self, db: Session):
        self.db = db

    def create_workflow(self, source_video_id: str) -> Workflow:
        workflow = Workflow(
            id=str(uuid.uuid4()),
            source_video_id=source_video_id,
            current_stage=WorkflowStage.INGEST.value,
            status="running",
            started_at=datetime.now(UTC),
        )
        self.db.add(workflow)

        # Create step entries for all stages
        from backend.services.workflow.stages import STAGE_PIPELINE
        for stage_def in STAGE_PIPELINE:
            step = WorkflowStep(
                id=str(uuid.uuid4()),
                workflow_id=workflow.id,
                stage=stage_def.stage.value,
                status="pending",
            )
            self.db.add(step)

        self.db.commit()
        self.db.refresh(workflow)
        logger.info(f"Created workflow {workflow.id} for video {source_video_id}")
        return workflow

    def get_workflow(self, workflow_id: str) -> Optional[Workflow]:
        return self.db.query(Workflow).filter(Workflow.id == workflow_id).first()

    def get_workflow_by_video(self, source_video_id: str) -> Optional[Workflow]:
        return self.db.query(Workflow).filter(
            Workflow.source_video_id == source_video_id
        ).first()

    def get_current_step(self, workflow: Workflow) -> Optional[WorkflowStep]:
        return self.db.query(WorkflowStep).filter(
            WorkflowStep.workflow_id == workflow.id,
            WorkflowStep.stage == workflow.current_stage,
        ).first()

    def start_step(self, workflow: Workflow) -> WorkflowStep:
        step = self.get_current_step(workflow)
        if step:
            step.status = "running"
            step.started_at = datetime.now(UTC)
            self.db.commit()
            logger.info(f"Started step: {step.stage}")
        return step

    def complete_step(self, workflow: Workflow, output_data: str = None) -> WorkflowStep:
        step = self.get_current_step(workflow)
        if step:
            step.status = "completed"
            step.completed_at = datetime.now(UTC)
            step.output_data = output_data
            self.db.commit()
            logger.info(f"Completed step: {step.stage}")
        return step

    def fail_step(self, workflow: Workflow, error_message: str) -> WorkflowStep:
        step = self.get_current_step(workflow)
        if step:
            step.status = "failed"
            step.completed_at = datetime.now(UTC)
            step.error_message = error_message
            workflow.status = "failed"
            self.db.commit()
            logger.error(f"Failed step {step.stage}: {error_message}")
        return step

    def advance(self, workflow: Workflow) -> Optional[WorkflowStage]:
        """Advance to next stage. Returns new stage or None if complete."""
        next_stage = get_next_stage(WorkflowStage(workflow.current_stage))

        if next_stage is None:
            workflow.status = "completed"
            workflow.completed_at = datetime.now(UTC)
            self.db.commit()
            logger.info(f"Workflow {workflow.id} completed")
            return None

        workflow.current_stage = next_stage.value
        self.db.commit()
        logger.info(f"Advanced to stage: {next_stage.value}")

        # If human stage, pause and wait
        if is_human_stage(next_stage):
            self._pause_for_review(workflow)
            return next_stage

        return next_stage

    def _pause_for_review(self, workflow: Workflow):
        workflow.status = "awaiting_review"
        step = self.get_current_step(workflow)
        if step:
            step.status = "awaiting_review"
        self.db.commit()
        logger.info(f"Paused for human review at: {workflow.current_stage}")

    def submit_review(self, workflow, review_data: dict):
        """Mark review step as completed with review data."""
        step = self.get_current_step(workflow)
        if step:
            step.status = "completed"
            step.output_data = str(review_data)
            step.completed_at = datetime.utcnow()
        workflow.status = "running"
        self.db.commit()
        return workflow.current_stage

    def navigate_to_stage(self, workflow: Workflow, target_stage: str):
        """Navigate back to a completed human review stage for editing."""
        target = WorkflowStage(target_stage)

        if target not in HUMAN_REVIEW_STAGES:
            raise ValueError(f"{target_stage} is not a human review stage")

        # Use return_stage as the boundary when already in back-nav mode,
        # otherwise use current_stage
        boundary = WorkflowStage(workflow.return_stage) if workflow.return_stage else WorkflowStage(workflow.current_stage)

        if get_stage_index(target) >= get_stage_index(boundary):
            raise ValueError(f"{target_stage} is not earlier than {boundary.value}")

        # Check that the target step was previously completed (or currently being reviewed)
        target_step = self.db.query(WorkflowStep).filter(
            WorkflowStep.workflow_id == workflow.id,
            WorkflowStep.stage == target_stage,
        ).first()
        if not target_step or target_step.status not in ("completed", "awaiting_review"):
            raise ValueError(f"Stage {target_stage} has not been completed yet")

        # Restore current back-nav step to completed before moving
        if workflow.return_stage:
            current_step = self.get_current_step(workflow)
            if current_step and current_step.status == "awaiting_review":
                current_step.status = "completed"
                current_step.completed_at = datetime.now(UTC)

        # Enter or continue back-navigation mode — preserve original return_stage
        if not workflow.return_stage:
            workflow.return_stage = workflow.current_stage
        workflow.current_stage = target_stage
        workflow.status = "awaiting_review"

        target_step.status = "awaiting_review"
        self.db.commit()
        logger.info(f"Navigated back from {workflow.return_stage} to {target_stage}")

    def return_from_navigation(self, workflow: Workflow, rerun_downstream: bool):
        """Return from back-navigation mode, optionally re-running downstream auto stages."""
        if not workflow.return_stage:
            raise ValueError("Workflow is not in back-navigation mode")

        current = WorkflowStage(workflow.current_stage)
        return_to = WorkflowStage(workflow.return_stage)
        stages_to_rerun = []

        if rerun_downstream:
            # Find auto stages between current (edited) stage and return_stage
            auto_stages = get_auto_stages_between(current, return_to)
            # Also include human stages between them that need to be re-passed
            all_between = get_stages_between(current, return_to)

            # Reset all intervening steps to pending
            for stage in all_between:
                step = self.db.query(WorkflowStep).filter(
                    WorkflowStep.workflow_id == workflow.id,
                    WorkflowStep.stage == stage.value,
                ).first()
                if step:
                    step.status = "pending"
                    step.started_at = None
                    step.completed_at = None

            # Mark current (edited) step as completed
            current_step = self.get_current_step(workflow)
            if current_step:
                current_step.status = "completed"
                current_step.completed_at = datetime.now(UTC)

            # Advance to the first stage after current
            if all_between:
                workflow.current_stage = all_between[0].value
                workflow.status = "running"
            else:
                workflow.current_stage = workflow.return_stage
                workflow.status = "awaiting_review"

            stages_to_rerun = [s.value for s in all_between]
        else:
            # Skip re-run: mark edited step as completed and jump back
            current_step = self.get_current_step(workflow)
            if current_step:
                current_step.status = "completed"
                current_step.completed_at = datetime.now(UTC)

            workflow.current_stage = workflow.return_stage
            workflow.status = "awaiting_review"

        # Also restore the return_stage step to awaiting_review if we're jumping back directly
        if not rerun_downstream or not stages_to_rerun:
            return_step = self.db.query(WorkflowStep).filter(
                WorkflowStep.workflow_id == workflow.id,
                WorkflowStep.stage == workflow.return_stage,
            ).first()
            if return_step:
                return_step.status = "awaiting_review"

        workflow.return_stage = None
        self.db.commit()
        logger.info(f"Returned from navigation, rerun={rerun_downstream}, stages={stages_to_rerun}")
        return stages_to_rerun

    def get_workflow_status(self, workflow: Workflow) -> dict:
        steps = self.db.query(WorkflowStep).filter(
            WorkflowStep.workflow_id == workflow.id
        ).order_by(WorkflowStep.created_at).all()

        return {
            "workflow_id": workflow.id,
            "current_stage": workflow.current_stage,
            "status": workflow.status,
            "return_stage": workflow.return_stage,
            "started_at": workflow.started_at.isoformat() if workflow.started_at else None,
            "completed_at": workflow.completed_at.isoformat() if workflow.completed_at else None,
            "steps": [
                {
                    "stage": s.stage,
                    "status": s.status,
                    "started_at": s.started_at.isoformat() if s.started_at else None,
                    "completed_at": s.completed_at.isoformat() if s.completed_at else None,
                    "error_message": s.error_message,
                }
                for s in steps
            ],
        }