"""Tests for the /api/videos/{video_id}/workflow and /api/workflows endpoints."""

import uuid
from datetime import UTC, datetime
from unittest.mock import patch, MagicMock

from backend.models.brand import Brand
from backend.models.project import Project
from backend.models.source_video import SourceVideo
from backend.models.workflow import Workflow
from backend.models.workflow_step import WorkflowStep


def _seed_video(db_session):
    """Create brand > project > video chain. Returns video."""
    brand = Brand(id=str(uuid.uuid4()), name="WFBrand")
    db_session.add(brand)
    db_session.flush()

    project = Project(id=str(uuid.uuid4()), brand_id=brand.id, name="WFProj")
    db_session.add(project)
    db_session.flush()

    video = SourceVideo(
        id=str(uuid.uuid4()),
        project_id=project.id,
        filename="wf_test.mp4",
        file_path="/fake/wf_test.mp4",
        status="uploaded",
    )
    db_session.add(video)
    db_session.commit()
    db_session.refresh(video)
    return video


def _seed_workflow(db_session, video, status="running", current_stage="ingest",
                    return_stage=None):
    """Create a workflow with a single step for the current stage."""
    wf = Workflow(
        id=str(uuid.uuid4()),
        source_video_id=video.id,
        current_stage=current_stage,
        status=status,
        return_stage=return_stage,
        started_at=datetime.now(UTC),
    )
    db_session.add(wf)
    db_session.flush()

    step = WorkflowStep(
        id=str(uuid.uuid4()),
        workflow_id=wf.id,
        stage=current_stage,
        status="pending" if status == "running" else status,
    )
    db_session.add(step)
    db_session.commit()
    db_session.refresh(wf)
    return wf


def _seed_workflow_with_all_steps(db_session, video, current_stage, status="awaiting_review",
                                   return_stage=None, completed_up_to=None):
    """Create a workflow with ALL 13 steps seeded. Steps up to completed_up_to are 'completed',
    the current_stage step gets the workflow's status, rest are 'pending'."""
    from backend.services.workflow.stages import STAGE_PIPELINE, WorkflowStage

    wf = Workflow(
        id=str(uuid.uuid4()),
        source_video_id=video.id,
        current_stage=current_stage,
        status=status,
        return_stage=return_stage,
        started_at=datetime.now(UTC),
    )
    db_session.add(wf)
    db_session.flush()

    if completed_up_to is None:
        completed_up_to = current_stage

    # Track whether we've passed the completed_up_to stage
    past_completed = False
    for stage_def in STAGE_PIPELINE:
        stage_val = stage_def.stage.value
        if stage_val == current_stage:
            step_status = status if status in ("awaiting_review",) else "pending"
        elif not past_completed:
            step_status = "completed"
        else:
            step_status = "pending"

        step = WorkflowStep(
            id=str(uuid.uuid4()),
            workflow_id=wf.id,
            stage=stage_val,
            status=step_status,
            completed_at=datetime.now(UTC) if step_status == "completed" else None,
        )
        db_session.add(step)

        if stage_val == completed_up_to:
            past_completed = True

    db_session.commit()
    db_session.refresh(wf)
    return wf


class TestStartWorkflow:
    @patch("backend.api.workflows.start_workflow_background")
    def test_start_workflow_success(self, mock_bg, client, db_session):
        video = _seed_video(db_session)
        resp = client.post(f"/api/videos/{video.id}/workflow/start")
        assert resp.status_code == 200
        data = resp.json()
        assert "workflow_id" in data
        assert data["status"] == "started"
        mock_bg.assert_called_once()

    @patch("backend.api.workflows.start_workflow_background")
    def test_start_workflow_duplicate(self, mock_bg, client, db_session):
        video = _seed_video(db_session)
        # First start succeeds
        client.post(f"/api/videos/{video.id}/workflow/start")
        # Second start should conflict
        resp = client.post(f"/api/videos/{video.id}/workflow/start")
        assert resp.status_code == 409

    def test_start_workflow_video_not_found(self, client):
        resp = client.post("/api/videos/bad-id/workflow/start")
        assert resp.status_code == 404


class TestGetWorkflowStatus:
    def test_get_status_success(self, client, db_session):
        video = _seed_video(db_session)
        wf = _seed_workflow(db_session, video)
        resp = client.get(f"/api/videos/{video.id}/workflow")
        assert resp.status_code == 200
        data = resp.json()
        assert data["workflow_id"] == wf.id
        assert data["current_stage"] == "ingest"
        assert data["status"] == "running"
        assert isinstance(data["steps"], list)

    def test_get_status_not_found(self, client, db_session):
        video = _seed_video(db_session)
        resp = client.get(f"/api/videos/{video.id}/workflow")
        assert resp.status_code == 404


class TestSubmitReview:
    @patch("backend.api.workflows.resume_workflow_background")
    def test_submit_review_approve(self, mock_resume, client, db_session):
        video = _seed_video(db_session)
        wf = _seed_workflow(db_session, video, status="awaiting_review", current_stage="review_transcription")
        resp = client.post(
            f"/api/workflows/{wf.id}/review",
            json={"action": "approve"},
        )
        assert resp.status_code == 200
        assert resp.json()["status"] == "resumed"
        mock_resume.assert_called_once()

    def test_submit_review_wrong_status(self, client, db_session):
        video = _seed_video(db_session)
        wf = _seed_workflow(db_session, video, status="running")
        resp = client.post(
            f"/api/workflows/{wf.id}/review",
            json={"action": "approve"},
        )
        assert resp.status_code == 400

    def test_submit_review_workflow_not_found(self, client):
        resp = client.post(
            "/api/workflows/bad-id/review",
            json={"action": "approve"},
        )
        assert resp.status_code == 404


class TestPendingReview:
    def test_pending_review_true(self, client, db_session):
        video = _seed_video(db_session)
        wf = _seed_workflow(db_session, video, status="awaiting_review", current_stage="review_clips")
        resp = client.get(f"/api/workflows/{wf.id}/pending-review")
        assert resp.status_code == 200
        data = resp.json()
        assert data["pending"] is True
        assert data["current_stage"] == "review_clips"

    def test_pending_review_false(self, client, db_session):
        video = _seed_video(db_session)
        wf = _seed_workflow(db_session, video, status="running")
        resp = client.get(f"/api/workflows/{wf.id}/pending-review")
        assert resp.status_code == 200
        assert resp.json()["pending"] is False

    def test_pending_review_not_found(self, client):
        resp = client.get("/api/workflows/bad-id/pending-review")
        assert resp.status_code == 404


class TestNavigateBack:
    def test_navigate_back_endpoint(self, client, db_session):
        """POST navigate-back succeeds when at a human review stage."""
        video = _seed_video(db_session)
        wf = _seed_workflow_with_all_steps(
            db_session, video,
            current_stage="review_content",
            status="awaiting_review",
            completed_up_to="review_content",
        )
        resp = client.post(
            f"/api/workflows/{wf.id}/navigate-back",
            json={"target_stage": "review_clips"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["navigated_to"] == "review_clips"

    def test_navigate_back_while_already_navigating(self, client, db_session):
        """POST navigate-back again during back-nav succeeds (multi-hop)."""
        video = _seed_video(db_session)
        wf = _seed_workflow_with_all_steps(
            db_session, video,
            current_stage="review_content",
            status="awaiting_review",
            completed_up_to="review_content",
        )
        # First navigation
        resp1 = client.post(
            f"/api/workflows/{wf.id}/navigate-back",
            json={"target_stage": "review_clips"},
        )
        assert resp1.status_code == 200

        # Second navigation (multi-hop) — should succeed, not 400
        resp2 = client.post(
            f"/api/workflows/{wf.id}/navigate-back",
            json={"target_stage": "review_transcription"},
        )
        assert resp2.status_code == 200
        assert resp2.json()["navigated_to"] == "review_transcription"

    def test_navigate_back_wrong_status(self, client, db_session):
        """Cannot navigate back when workflow is not awaiting_review."""
        video = _seed_video(db_session)
        wf = _seed_workflow_with_all_steps(
            db_session, video,
            current_stage="detect_faces",
            status="running",
            completed_up_to="detect_faces",
        )
        resp = client.post(
            f"/api/workflows/{wf.id}/navigate-back",
            json={"target_stage": "review_transcription"},
        )
        assert resp.status_code == 400

    def test_navigate_back_not_found(self, client):
        resp = client.post(
            "/api/workflows/bad-id/navigate-back",
            json={"target_stage": "review_clips"},
        )
        assert resp.status_code == 404


class TestReturnFromNavigation:
    @patch("backend.api.workflows.rerun_stages_background")
    def test_return_from_navigation_endpoint(self, mock_rerun, client, db_session):
        """POST return-from-navigation succeeds when in back-nav mode."""
        video = _seed_video(db_session)
        wf = _seed_workflow_with_all_steps(
            db_session, video,
            current_stage="review_clips",
            status="awaiting_review",
            return_stage="review_content",
            completed_up_to="review_content",
        )
        resp = client.post(
            f"/api/workflows/{wf.id}/return-from-navigation",
            json={"rerun_downstream": False},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["current_stage"] == "review_content"
        assert data["rerun_downstream"] is False

    def test_return_from_navigation_not_in_backnav(self, client, db_session):
        """Returns 400 when workflow is not in back-navigation mode."""
        video = _seed_video(db_session)
        wf = _seed_workflow_with_all_steps(
            db_session, video,
            current_stage="review_content",
            status="awaiting_review",
            completed_up_to="review_content",
        )
        resp = client.post(
            f"/api/workflows/{wf.id}/return-from-navigation",
            json={"rerun_downstream": False},
        )
        assert resp.status_code == 400

    def test_return_from_navigation_not_found(self, client):
        resp = client.post(
            "/api/workflows/bad-id/return-from-navigation",
            json={"rerun_downstream": False},
        )
        assert resp.status_code == 404
