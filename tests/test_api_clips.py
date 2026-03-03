"""Tests for the /api/clips endpoints."""

import uuid
from datetime import datetime

from backend.models.brand import Brand
from backend.models.project import Project
from backend.models.source_video import SourceVideo
from backend.models.clip import Clip
from backend.models.clip_variant import ClipVariant


def _seed_clip(db_session):
    """Create brand > project > video > clip chain. Returns (video, clip)."""
    brand = Brand(id=str(uuid.uuid4()), name="ClipBrand")
    db_session.add(brand)
    db_session.flush()

    project = Project(id=str(uuid.uuid4()), brand_id=brand.id, name="ClipProj")
    db_session.add(project)
    db_session.flush()

    video = SourceVideo(
        id=str(uuid.uuid4()),
        project_id=project.id,
        filename="clip_test.mp4",
        file_path="/fake/clip_test.mp4",
        status="uploaded",
    )
    db_session.add(video)
    db_session.flush()

    clip = Clip(
        id=str(uuid.uuid4()),
        source_video_id=video.id,
        start_time=10.0,
        end_time=40.0,
        duration=30.0,
        suggested_hook="Check this out!",
        suggested_caption="A great moment",
        status="pending",
    )
    db_session.add(clip)
    db_session.commit()
    db_session.refresh(clip)
    return video, clip


class TestGetClip:
    def test_get_clip_success(self, client, db_session):
        _, clip = _seed_clip(db_session)
        resp = client.get(f"/api/clips/{clip.id}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["id"] == clip.id
        assert data["start_time"] == 10.0
        assert data["suggested_hook"] == "Check this out!"

    def test_get_clip_not_found(self, client):
        resp = client.get("/api/clips/bad-id")
        assert resp.status_code == 404


class TestUpdateClip:
    def test_update_clip_hook(self, client, db_session):
        _, clip = _seed_clip(db_session)
        resp = client.put(
            f"/api/clips/{clip.id}",
            json={"hook_edited": "Edited hook text"},
        )
        assert resp.status_code == 200
        assert resp.json()["hook_edited"] == "Edited hook text"

    def test_update_clip_caption(self, client, db_session):
        _, clip = _seed_clip(db_session)
        resp = client.put(
            f"/api/clips/{clip.id}",
            json={"suggested_caption": "New caption"},
        )
        assert resp.status_code == 200
        assert resp.json()["suggested_caption"] == "New caption"

    def test_update_clip_not_found(self, client):
        resp = client.put("/api/clips/bad-id", json={"status": "approved"})
        assert resp.status_code == 404


class TestApproveClip:
    def test_approve_clip_success(self, client, db_session):
        _, clip = _seed_clip(db_session)
        resp = client.post(f"/api/clips/{clip.id}/approve")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "approved"
        assert data["hook_approved"] is True

    def test_approve_clip_not_found(self, client):
        resp = client.post("/api/clips/bad-id/approve")
        assert resp.status_code == 404


class TestRejectClip:
    def test_reject_clip_success(self, client, db_session):
        _, clip = _seed_clip(db_session)
        resp = client.post(f"/api/clips/{clip.id}/reject")
        assert resp.status_code == 200
        assert resp.json()["status"] == "rejected"

    def test_reject_clip_not_found(self, client):
        resp = client.post("/api/clips/bad-id/reject")
        assert resp.status_code == 404


class TestClipVariants:
    def test_get_variants_empty(self, client, db_session):
        _, clip = _seed_clip(db_session)
        resp = client.get(f"/api/clips/{clip.id}/variants")
        assert resp.status_code == 200
        assert resp.json() == []

    def test_get_variants_returns_seeded(self, client, db_session):
        _, clip = _seed_clip(db_session)
        variant = ClipVariant(
            id=str(uuid.uuid4()),
            clip_id=clip.id,
            variant_type="vertical",
            aspect_ratio="9:16",
            crop_x=420,
            crop_y=0,
            crop_width=1080,
            crop_height=1920,
            output_width=1080,
            output_height=1920,
            status="pending",
        )
        db_session.add(variant)
        db_session.commit()

        resp = client.get(f"/api/clips/{clip.id}/variants")
        assert resp.status_code == 200
        variants = resp.json()
        assert len(variants) == 1
        assert variants[0]["variant_type"] == "vertical"
        assert variants[0]["aspect_ratio"] == "9:16"
