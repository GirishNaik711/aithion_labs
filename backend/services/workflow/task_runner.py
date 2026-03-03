import logging
from sqlalchemy.orm import Session

from backend.services.workflow.stages import WorkflowStage, get_stage_definition, is_human_stage
from backend.services.workflow.engine import WorkflowEngine
from backend.database import SessionLocal

logger = logging.getLogger(__name__)

# Processor registry
_processors = {}


def register_processor(stage: WorkflowStage):
    """Decorator to register a stage processor function."""
    def decorator(func):
        _processors[stage.value] = func
        return func
    return decorator


def get_processor(stage: str):
    """Get registered processor for a stage."""
    return _processors.get(stage)


async def run_workflow(source_video_id: str, workflow_id: str):
    """
    Execute workflow stages sequentially.
    Creates a FRESH database session for each stage to avoid stale data.
    """
    logger.info(f"Starting workflow {workflow_id[:8]}... for video {source_video_id[:8]}...")

    while True:
        # Fresh session for each iteration
        db = SessionLocal()
        try:
            engine = WorkflowEngine(db)
            workflow = engine.get_workflow(workflow_id)

            if not workflow:
                logger.error(f"Workflow {workflow_id} not found")
                return

            if workflow.status in ("completed", "failed"):
                logger.info(f"Workflow {workflow_id[:8]}... is {workflow.status}")
                return

            if workflow.status == "awaiting_review":
                logger.info(f"Workflow paused at {workflow.current_stage} for review")
                return

            current_stage = workflow.current_stage

            # Check if it's a human stage
            if is_human_stage(current_stage):
                engine.start_step(workflow)
                workflow.status = "awaiting_review"
                db.commit()
                logger.info(f"Workflow paused at {current_stage} for human review")
                return

            # Get processor for this stage
            processor = get_processor(current_stage)
            if not processor:
                logger.warning(f"No processor for stage {current_stage}, advancing")
                engine.start_step(workflow)
                engine.complete_step(workflow)
                next_stage = engine.advance(workflow)
                db.commit()
                if next_stage is None:
                    return
                continue

            # Execute processor
            logger.info(f"Running stage: {current_stage}")
            engine.start_step(workflow)
            db.commit()

            try:
                await processor(source_video_id, workflow_id, db)

                # Refresh workflow after processor may have modified db
                db.refresh(workflow)
                engine.complete_step(workflow)
                next_stage = engine.advance(workflow)
                db.commit()

                if next_stage is None:
                    logger.info(f"Workflow {workflow_id[:8]}... completed")
                    return

            except Exception as e:
                logger.error(f"Stage {current_stage} failed: {e}", exc_info=True)
                db.rollback()
                # Re-fetch workflow after rollback
                workflow = engine.get_workflow(workflow_id)
                if workflow:
                    engine.fail_step(workflow, str(e))
                    db.commit()
                return

        finally:
            db.close()


async def run_stage_range(source_video_id: str, workflow_id: str, stop_at_stage: str):
    """Run auto stages sequentially until reaching stop_at_stage, then pause for review."""
    logger.info(f"Running stage range for workflow {workflow_id[:8]}... until {stop_at_stage}")

    while True:
        db = SessionLocal()
        try:
            engine = WorkflowEngine(db)
            workflow = engine.get_workflow(workflow_id)

            if not workflow:
                logger.error(f"Workflow {workflow_id} not found")
                return

            if workflow.status in ("completed", "failed"):
                logger.info(f"Workflow {workflow_id[:8]}... is {workflow.status}")
                return

            if workflow.status == "awaiting_review":
                logger.info(f"Workflow paused at {workflow.current_stage} for review")
                return

            current_stage = workflow.current_stage

            # If we've reached the stop_at_stage, pause for review
            if current_stage == stop_at_stage:
                if is_human_stage(current_stage):
                    engine.start_step(workflow)
                    workflow.status = "awaiting_review"
                    db.commit()
                    logger.info(f"Reached stop stage {stop_at_stage}, pausing for review")
                return

            # Check if it's a human stage (shouldn't happen in range run, but handle it)
            if is_human_stage(current_stage):
                engine.start_step(workflow)
                workflow.status = "awaiting_review"
                db.commit()
                logger.info(f"Hit human stage {current_stage}, pausing")
                return

            # Get processor for this stage
            processor = get_processor(current_stage)
            if not processor:
                logger.warning(f"No processor for stage {current_stage}, advancing")
                engine.start_step(workflow)
                engine.complete_step(workflow)
                next_stage = engine.advance(workflow)
                db.commit()
                if next_stage is None:
                    return
                continue

            # Execute processor
            logger.info(f"Running stage: {current_stage}")
            engine.start_step(workflow)
            db.commit()

            try:
                await processor(source_video_id, workflow_id, db)

                db.refresh(workflow)
                engine.complete_step(workflow)
                next_stage = engine.advance(workflow)
                db.commit()

                if next_stage is None:
                    logger.info(f"Workflow {workflow_id[:8]}... completed")
                    return

            except Exception as e:
                logger.error(f"Stage {current_stage} failed: {e}", exc_info=True)
                db.rollback()
                workflow = engine.get_workflow(workflow_id)
                if workflow:
                    engine.fail_step(workflow, str(e))
                    db.commit()
                return

        finally:
            db.close()


async def resume_workflow(workflow_id: str):
    """Resume workflow after human review."""
    logger.info(f"Resuming workflow {workflow_id[:8]}...")

    # Get source_video_id from workflow
    db = SessionLocal()
    try:
        engine = WorkflowEngine(db)
        workflow = engine.get_workflow(workflow_id)
        if not workflow:
            logger.error(f"Workflow {workflow_id} not found")
            return
        source_video_id = workflow.source_video_id

        # Complete the review step and advance
        engine.complete_step(workflow)
        next_stage = engine.advance(workflow)
        db.commit()

        if next_stage is None:
            logger.info(f"Workflow {workflow_id[:8]}... completed after review")
            return
    finally:
        db.close()

    # Continue running with fresh sessions
    await run_workflow(source_video_id, workflow_id)