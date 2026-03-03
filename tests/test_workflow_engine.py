import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy.orm import Session

from backend.models.brand import Brand
from backend.models.project import Project
from backend.models.source_video import SourceVideo
from backend.models.workflow import Workflow
from backend.models.workflow_step import WorkflowStep
from backend.services.workflow.engine import WorkflowEngine
from backend.services.workflow.stages import STAGE_PIPELINE, WorkflowStage


@pytest.fixture
def source_video(db_session: Session, sample_project):
    """Create a source video for workflow tests."""
    video = SourceVideo(
        id=str(uuid.uuid4()),
        project_id=sample_project.id,
        filename="test_video.mp4",
        file_path="/fake/path/test_video.mp4",
        status="pending",
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    db_session.add(video)
    db_session.commit()
    db_session.refresh(video)
    return video


@pytest.fixture
def engine(db_session: Session):
    return WorkflowEngine(db_session)


@pytest.fixture
def workflow(engine: WorkflowEngine, source_video):
    return engine.create_workflow(source_video.id)


class TestCreateWorkflow:
    def test_creates_workflow_record(self, engine, source_video, db_session):
        wf = engine.create_workflow(source_video.id)

        assert wf.id is not None
        assert wf.source_video_id == source_video.id
        assert wf.current_stage == WorkflowStage.INGEST.value
        assert wf.status == "running"
        assert wf.started_at is not None

    def test_creates_13_workflow_steps(self, engine, source_video, db_session):
        wf = engine.create_workflow(source_video.id)
        steps = db_session.query(WorkflowStep).filter(
            WorkflowStep.workflow_id == wf.id
        ).all()
        assert len(steps) == 13

    def test_all_steps_start_as_pending(self, engine, source_video, db_session):
        wf = engine.create_workflow(source_video.id)
        steps = db_session.query(WorkflowStep).filter(
            WorkflowStep.workflow_id == wf.id
        ).all()
        for step in steps:
            assert step.status == "pending"

    def test_step_stages_match_pipeline(self, engine, source_video, db_session):
        wf = engine.create_workflow(source_video.id)
        steps = db_session.query(WorkflowStep).filter(
            WorkflowStep.workflow_id == wf.id
        ).all()
        expected_stages = {s.stage.value for s in STAGE_PIPELINE}
        actual_stages = {step.stage for step in steps}
        assert actual_stages == expected_stages


class TestGetWorkflow:
    def test_returns_workflow_by_id(self, engine, workflow):
        result = engine.get_workflow(workflow.id)
        assert result is not None
        assert result.id == workflow.id

    def test_returns_none_for_missing_id(self, engine):
        result = engine.get_workflow("nonexistent-id")
        assert result is None

    def test_get_by_video(self, engine, workflow, source_video):
        result = engine.get_workflow_by_video(source_video.id)
        assert result is not None
        assert result.id == workflow.id


class TestStartStep:
    def test_sets_status_to_running(self, engine, workflow, db_session):
        step = engine.start_step(workflow)
        assert step.status == "running"

    def test_sets_started_at(self, engine, workflow):
        step = engine.start_step(workflow)
        assert step.started_at is not None

    def test_starts_correct_stage(self, engine, workflow):
        step = engine.start_step(workflow)
        assert step.stage == WorkflowStage.INGEST.value


class TestCompleteStep:
    def test_sets_status_to_completed(self, engine, workflow):
        engine.start_step(workflow)
        step = engine.complete_step(workflow)
        assert step.status == "completed"

    def test_sets_completed_at(self, engine, workflow):
        engine.start_step(workflow)
        step = engine.complete_step(workflow)
        assert step.completed_at is not None

    def test_stores_output_data(self, engine, workflow):
        engine.start_step(workflow)
        step = engine.complete_step(workflow, output_data='{"result": "ok"}')
        assert step.output_data == '{"result": "ok"}'


class TestFailStep:
    def test_sets_step_status_to_failed(self, engine, workflow):
        engine.start_step(workflow)
        step = engine.fail_step(workflow, "Something broke")
        assert step.status == "failed"

    def test_sets_workflow_status_to_failed(self, engine, workflow):
        engine.start_step(workflow)
        engine.fail_step(workflow, "Something broke")
        assert workflow.status == "failed"

    def test_stores_error_message(self, engine, workflow):
        engine.start_step(workflow)
        step = engine.fail_step(workflow, "Something broke")
        assert step.error_message == "Something broke"

    def test_sets_completed_at(self, engine, workflow):
        engine.start_step(workflow)
        step = engine.fail_step(workflow, "err")
        assert step.completed_at is not None


class TestAdvance:
    def test_advances_to_next_stage(self, engine, workflow):
        engine.start_step(workflow)
        engine.complete_step(workflow)
        next_stage = engine.advance(workflow)
        assert next_stage == WorkflowStage.TRANSCRIBE
        assert workflow.current_stage == WorkflowStage.TRANSCRIBE.value

    def test_advance_to_human_stage_pauses_workflow(self, engine, workflow):
        # INGEST -> TRANSCRIBE (auto)
        engine.start_step(workflow)
        engine.complete_step(workflow)
        engine.advance(workflow)

        # TRANSCRIBE -> REVIEW_TRANSCRIPTION (human)
        engine.start_step(workflow)
        engine.complete_step(workflow)
        next_stage = engine.advance(workflow)

        assert next_stage == WorkflowStage.REVIEW_TRANSCRIPTION
        assert workflow.status == "awaiting_review"
        assert workflow.current_stage == WorkflowStage.REVIEW_TRANSCRIPTION.value

    def test_advance_sets_human_step_to_awaiting_review(self, engine, workflow, db_session):
        # Advance through INGEST -> TRANSCRIBE -> REVIEW_TRANSCRIPTION
        engine.start_step(workflow)
        engine.complete_step(workflow)
        engine.advance(workflow)

        engine.start_step(workflow)
        engine.complete_step(workflow)
        engine.advance(workflow)

        step = db_session.query(WorkflowStep).filter(
            WorkflowStep.workflow_id == workflow.id,
            WorkflowStep.stage == WorkflowStage.REVIEW_TRANSCRIPTION.value,
        ).first()
        assert step.status == "awaiting_review"

    def test_advance_from_last_auto_stage_completes_workflow(self, engine, workflow):
        # Set workflow to COMPLETE stage directly
        workflow.current_stage = WorkflowStage.EXPORT.value
        engine.start_step(workflow)
        engine.complete_step(workflow)
        next_stage = engine.advance(workflow)

        # Now at COMPLETE, advance again
        assert workflow.current_stage == WorkflowStage.COMPLETE.value
        result = engine.advance(workflow)
        assert result is None
        assert workflow.status == "completed"
        assert workflow.completed_at is not None


class TestSubmitReview:
    def _advance_to_review(self, engine, workflow):
        """Helper: advance workflow to REVIEW_TRANSCRIPTION."""
        # INGEST
        engine.start_step(workflow)
        engine.complete_step(workflow)
        engine.advance(workflow)
        # TRANSCRIBE
        engine.start_step(workflow)
        engine.complete_step(workflow)
        engine.advance(workflow)
        # Now at REVIEW_TRANSCRIPTION (human, awaiting_review)

    def test_submit_review_completes_step(self, engine, workflow, db_session):
        self._advance_to_review(engine, workflow)
        engine.submit_review(workflow, {"approved": True})

        step = db_session.query(WorkflowStep).filter(
            WorkflowStep.workflow_id == workflow.id,
            WorkflowStep.stage == WorkflowStage.REVIEW_TRANSCRIPTION.value,
        ).first()
        assert step.status == "completed"
        assert step.completed_at is not None

    def test_submit_review_stores_review_data(self, engine, workflow, db_session):
        self._advance_to_review(engine, workflow)
        engine.submit_review(workflow, {"approved": True, "notes": "Looks good"})

        step = db_session.query(WorkflowStep).filter(
            WorkflowStep.workflow_id == workflow.id,
            WorkflowStep.stage == WorkflowStage.REVIEW_TRANSCRIPTION.value,
        ).first()
        assert '"approved": true' in step.output_data

    def test_submit_review_advances_to_next_auto_stage(self, engine, workflow):
        self._advance_to_review(engine, workflow)
        next_stage = engine.submit_review(workflow, {"approved": True})

        assert next_stage == WorkflowStage.DETECT_FACES
        assert workflow.current_stage == WorkflowStage.DETECT_FACES.value
        assert workflow.status == "running"

    def test_submit_review_with_no_data(self, engine, workflow, db_session):
        self._advance_to_review(engine, workflow)
        next_stage = engine.submit_review(workflow)

        assert next_stage == WorkflowStage.DETECT_FACES
        step = db_session.query(WorkflowStep).filter(
            WorkflowStep.workflow_id == workflow.id,
            WorkflowStep.stage == WorkflowStage.REVIEW_TRANSCRIPTION.value,
        ).first()
        assert step.output_data is None


def _run_auto_stage(engine, workflow):
    """Start, complete, and advance past an auto stage."""
    engine.start_step(workflow)
    engine.complete_step(workflow)
    engine.advance(workflow)


def _pass_human_stage(engine, workflow):
    """Submit review and advance past a human stage (must be awaiting_review)."""
    engine.submit_review(workflow, {"action": "approve"})
    engine.advance(workflow)


def _advance_to_review_content(engine, workflow):
    """Advance workflow to REVIEW_CONTENT (awaiting_review)."""
    # INGEST (auto) -> TRANSCRIBE
    _run_auto_stage(engine, workflow)
    # TRANSCRIBE (auto) -> REVIEW_TRANSCRIPTION (human, pauses)
    _run_auto_stage(engine, workflow)
    # REVIEW_TRANSCRIPTION (human) -> DETECT_FACES
    _pass_human_stage(engine, workflow)
    # DETECT_FACES (auto) -> RECOMMEND_CLIPS
    _run_auto_stage(engine, workflow)
    # RECOMMEND_CLIPS (auto) -> REVIEW_CLIPS (human, pauses)
    _run_auto_stage(engine, workflow)
    # REVIEW_CLIPS (human) -> GENERATE_HOOKS
    _pass_human_stage(engine, workflow)
    # GENERATE_HOOKS (auto) -> GENERATE_CAPTIONS
    _run_auto_stage(engine, workflow)
    # GENERATE_CAPTIONS (auto) -> REVIEW_CONTENT (human, pauses)
    _run_auto_stage(engine, workflow)
    # Now at REVIEW_CONTENT, awaiting_review


def _advance_to_review_clips(engine, workflow):
    """Advance workflow to REVIEW_CLIPS (awaiting_review)."""
    _run_auto_stage(engine, workflow)  # INGEST -> TRANSCRIBE
    _run_auto_stage(engine, workflow)  # TRANSCRIBE -> REVIEW_TRANSCRIPTION
    _pass_human_stage(engine, workflow)  # REVIEW_TRANSCRIPTION -> DETECT_FACES
    _run_auto_stage(engine, workflow)  # DETECT_FACES -> RECOMMEND_CLIPS
    _run_auto_stage(engine, workflow)  # RECOMMEND_CLIPS -> REVIEW_CLIPS
    # Now at REVIEW_CLIPS, awaiting_review


class TestNavigateToStage:
    """Tests for back-navigation via navigate_to_stage."""

    def test_navigate_to_stage_basic(self, engine, workflow, db_session):
        """Navigate from REVIEW_CONTENT back to REVIEW_CLIPS."""
        _advance_to_review_content(engine, workflow)
        assert workflow.current_stage == WorkflowStage.REVIEW_CONTENT.value
        assert workflow.status == "awaiting_review"

        engine.navigate_to_stage(workflow, WorkflowStage.REVIEW_CLIPS.value)

        assert workflow.current_stage == WorkflowStage.REVIEW_CLIPS.value
        assert workflow.return_stage == WorkflowStage.REVIEW_CONTENT.value
        assert workflow.status == "awaiting_review"

        # Target step should be awaiting_review
        target_step = db_session.query(WorkflowStep).filter(
            WorkflowStep.workflow_id == workflow.id,
            WorkflowStep.stage == WorkflowStage.REVIEW_CLIPS.value,
        ).first()
        assert target_step.status == "awaiting_review"

    def test_navigate_to_stage_invalid_target(self, engine, workflow):
        """Non-human-review stage raises ValueError."""
        _advance_to_review_content(engine, workflow)

        with pytest.raises(ValueError, match="not a human review stage"):
            engine.navigate_to_stage(workflow, WorkflowStage.DETECT_FACES.value)

    def test_navigate_to_stage_forward_raises(self, engine, workflow):
        """Target at or after current stage raises ValueError."""
        _advance_to_review_clips(engine, workflow)

        with pytest.raises(ValueError, match="not earlier than"):
            engine.navigate_to_stage(workflow, WorkflowStage.REVIEW_CONTENT.value)

    def test_navigate_to_stage_multi_hop(self, engine, workflow, db_session):
        """Navigate from REVIEW_CONTENT to REVIEW_CLIPS, then to REVIEW_TRANSCRIPTION.

        return_stage should stay at REVIEW_CONTENT (the original departure point).
        """
        _advance_to_review_content(engine, workflow)

        # First hop: REVIEW_CONTENT -> REVIEW_CLIPS
        engine.navigate_to_stage(workflow, WorkflowStage.REVIEW_CLIPS.value)
        assert workflow.return_stage == WorkflowStage.REVIEW_CONTENT.value
        assert workflow.current_stage == WorkflowStage.REVIEW_CLIPS.value

        # Second hop: REVIEW_CLIPS -> REVIEW_TRANSCRIPTION
        engine.navigate_to_stage(workflow, WorkflowStage.REVIEW_TRANSCRIPTION.value)
        # return_stage should be preserved as REVIEW_CONTENT (original)
        assert workflow.return_stage == WorkflowStage.REVIEW_CONTENT.value
        assert workflow.current_stage == WorkflowStage.REVIEW_TRANSCRIPTION.value

        # The previous back-nav step (REVIEW_CLIPS) should be restored to completed
        review_clips_step = db_session.query(WorkflowStep).filter(
            WorkflowStep.workflow_id == workflow.id,
            WorkflowStep.stage == WorkflowStage.REVIEW_CLIPS.value,
        ).first()
        assert review_clips_step.status == "completed"

        # The new target (REVIEW_TRANSCRIPTION) should be awaiting_review
        review_trans_step = db_session.query(WorkflowStep).filter(
            WorkflowStep.workflow_id == workflow.id,
            WorkflowStep.stage == WorkflowStage.REVIEW_TRANSCRIPTION.value,
        ).first()
        assert review_trans_step.status == "awaiting_review"


class TestReturnFromNavigation:
    """Tests for return_from_navigation."""

    def test_return_from_navigation_skip_rerun(self, engine, workflow, db_session):
        """Return without rerun jumps back to return_stage."""
        _advance_to_review_content(engine, workflow)
        engine.navigate_to_stage(workflow, WorkflowStage.REVIEW_CLIPS.value)

        stages_to_rerun = engine.return_from_navigation(workflow, rerun_downstream=False)

        assert stages_to_rerun == []
        assert workflow.current_stage == WorkflowStage.REVIEW_CONTENT.value
        assert workflow.return_stage is None
        assert workflow.status == "awaiting_review"

        # The edited step (REVIEW_CLIPS) should be completed
        edited_step = db_session.query(WorkflowStep).filter(
            WorkflowStep.workflow_id == workflow.id,
            WorkflowStep.stage == WorkflowStage.REVIEW_CLIPS.value,
        ).first()
        assert edited_step.status == "completed"

    def test_return_from_navigation_with_rerun(self, engine, workflow, db_session):
        """Return with rerun resets intermediate steps to pending."""
        _advance_to_review_content(engine, workflow)
        engine.navigate_to_stage(workflow, WorkflowStage.REVIEW_CLIPS.value)

        stages_to_rerun = engine.return_from_navigation(workflow, rerun_downstream=True)

        # Stages between REVIEW_CLIPS and REVIEW_CONTENT (exclusive):
        # GENERATE_HOOKS, GENERATE_CAPTIONS
        assert WorkflowStage.GENERATE_HOOKS.value in stages_to_rerun
        assert WorkflowStage.GENERATE_CAPTIONS.value in stages_to_rerun
        assert workflow.return_stage is None
        assert workflow.status == "running"

        # Intermediate steps should be reset to pending
        for stage_val in stages_to_rerun:
            step = db_session.query(WorkflowStep).filter(
                WorkflowStep.workflow_id == workflow.id,
                WorkflowStep.stage == stage_val,
            ).first()
            assert step.status == "pending"

    def test_return_from_navigation_not_in_backnav_raises(self, engine, workflow):
        """Calling return_from_navigation without being in back-nav mode raises."""
        with pytest.raises(ValueError, match="not in back-navigation mode"):
            engine.return_from_navigation(workflow, rerun_downstream=False)


class TestGetWorkflowStatus:
    def test_returns_correct_initial_status(self, engine, workflow):
        status = engine.get_workflow_status(workflow)
        assert status["workflow_id"] == workflow.id
        assert status["current_stage"] == WorkflowStage.INGEST.value
        assert status["status"] == "running"
        assert status["started_at"] is not None
        assert status["completed_at"] is None

    def test_returns_all_13_steps(self, engine, workflow):
        status = engine.get_workflow_status(workflow)
        assert len(status["steps"]) == 13

    def test_step_dict_contains_expected_keys(self, engine, workflow):
        status = engine.get_workflow_status(workflow)
        for step in status["steps"]:
            assert "stage" in step
            assert "status" in step
            assert "started_at" in step
            assert "completed_at" in step
            assert "error_message" in step

    def test_reflects_in_progress_state(self, engine, workflow):
        engine.start_step(workflow)
        status = engine.get_workflow_status(workflow)

        ingest_step = next(s for s in status["steps"] if s["stage"] == "ingest")
        assert ingest_step["status"] == "running"
        assert ingest_step["started_at"] is not None
