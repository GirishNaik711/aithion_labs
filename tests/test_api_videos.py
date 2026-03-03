"""Tests for the /api/projects/{project_id}/videos and /api/videos endpoints."""

import uuid
from datetime import datetime

from backend.models.brand import Brand
from backend.models.project import Project
from backend.models.source_video import SourceVideo
from backend.models.clip import Clip


def _seed_video(db_session):
    """Helper: create brand > project > source_video in the test DB.
    Returns (brand, project, video) model instances.
    """
    brand = Brand(id=str(uuid.uuid4()), name="VBrand")
    db_session.add(brand)
    db_session.flush()

    project = Project(id=str(uuid.uuid4()), brand_id=brand.id, name="VProject")
    db_session.add(project)
    db_session.flush()

    video = SourceVideo(
        id=str(uuid.uuid4()),
        project_id=project.id,
        filename="test.mp4",
        file_path="/fake/test.mp4",
        status="uploaded",
        transcript_text="Hello world",
        transcript_language="en",
        transcript_srt_path="/fake/test.srt",
    )
    db_session.add(video)
    db_session.commit()
    db_session.refresh(video)
    return brand, project, video


class TestListVideos:
    def test_list_videos_empty(self, client, db_session):
        brand = Brand(id=str(uuid.uuid4()), name="EmptyVBrand")
        db_session.add(brand)
        db_session.flush()
        project = Project(id=str(uuid.uuid4()), brand_id=brand.id, name="EmptyVProj")
        db_session.add(project)
        db_session.commit()

        resp = client.get(f"/api/projects/{project.id}/videos")
        assert resp.status_code == 200
        assert resp.json() == []

    def test_list_videos_returns_seeded(self, client, db_session):
        _, project, video = _seed_video(db_session)
        resp = client.get(f"/api/projects/{project.id}/videos")
        assert resp.status_code == 200
        videos = resp.json()
        assert len(videos) == 1
        assert videos[0]["id"] == video.id


class TestGetVideo:
    def test_get_video_success(self, client, db_session):
        _, _, video = _seed_video(db_session)
        resp = client.get(f"/api/videos/{video.id}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["filename"] == "test.mp4"
        assert data["status"] == "uploaded"

    def test_get_video_not_found(self, client):
        resp = client.get("/api/videos/bad-id")
        assert resp.status_code == 404


class TestDeleteVideo:
    def test_delete_video_success(self, client, db_session):
        _, _, video = _seed_video(db_session)
        resp = client.delete(f"/api/videos/{video.id}")
        assert resp.status_code == 200
        assert resp.json()["detail"] == "Video deleted"
        assert client.get(f"/api/videos/{video.id}").status_code == 404

    def test_delete_video_not_found(self, client):
        resp = client.delete("/api/videos/bad-id")
        assert resp.status_code == 404


class TestGetTranscript:
    def test_get_transcript_success(self, client, db_session):
        _, _, video = _seed_video(db_session)
        resp = client.get(f"/api/videos/{video.id}/transcript")
        assert resp.status_code == 200
        data = resp.json()
        assert data["video_id"] == video.id
        assert data["text"] == "Hello world"
        assert data["language"] == "en"

    def test_get_transcript_not_found(self, client):
        resp = client.get("/api/videos/bad-id/transcript")
        assert resp.status_code == 404


class TestGetVideoClips:
    def test_clips_empty(self, client, db_session):
        _, _, video = _seed_video(db_session)
        resp = client.get(f"/api/videos/{video.id}/clips")
        assert resp.status_code == 200
        assert resp.json() == []

    def test_clips_returns_seeded(self, client, db_session):
        _, _, video = _seed_video(db_session)
        clip = Clip(
            id=str(uuid.uuid4()),
            source_video_id=video.id,
            start_time=0.0,
            end_time=30.0,
            duration=30.0,
            status="pending",
        )
        db_session.add(clip)
        db_session.commit()

        resp = client.get(f"/api/videos/{video.id}/clips")
        assert resp.status_code == 200
        clips = resp.json()
        assert len(clips) == 1
        assert clips[0]["start_time"] == 0.0
        assert clips[0]["end_time"] == 30.0
