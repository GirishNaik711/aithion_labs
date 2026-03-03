"""Tests for the /api/credits endpoints."""

import uuid
from datetime import datetime

from backend.models.brand import Brand
from backend.models.project import Project
from backend.models.source_video import SourceVideo
from backend.models.api_usage import APIUsage


def _seed_usage(db_session, count=3):
    """Insert APIUsage records. Returns the list of records."""
    # Need a video for the FK
    brand = Brand(id=str(uuid.uuid4()), name="CreditBrand")
    db_session.add(brand)
    db_session.flush()
    project = Project(id=str(uuid.uuid4()), brand_id=brand.id, name="CreditProj")
    db_session.add(project)
    db_session.flush()
    video = SourceVideo(
        id=str(uuid.uuid4()),
        project_id=project.id,
        filename="credit.mp4",
        file_path="/fake/credit.mp4",
        status="uploaded",
    )
    db_session.add(video)
    db_session.flush()

    records = []
    for i in range(count):
        rec = APIUsage(
            id=str(uuid.uuid4()),
            provider="openai",
            service="text_generation",
            model="gpt-4o",
            tokens_input=100 * (i + 1),
            tokens_output=50 * (i + 1),
            estimated_cost=0.01 * (i + 1),
            source_video_id=video.id,
        )
        db_session.add(rec)
        records.append(rec)

    db_session.commit()
    return records


class TestUsageSummary:
    def test_usage_empty(self, client, db_session):
        resp = client.get("/api/credits/usage")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total_cost"] == 0.0
        assert data["total_tokens_input"] == 0
        assert data["total_tokens_output"] == 0
        assert data["entry_count"] == 0

    def test_usage_with_data(self, client, db_session):
        _seed_usage(db_session, count=3)
        resp = client.get("/api/credits/usage")
        assert resp.status_code == 200
        data = resp.json()
        # 100+200+300 = 600 input tokens
        assert data["total_tokens_input"] == 600
        # 50+100+150 = 300 output tokens
        assert data["total_tokens_output"] == 300
        assert data["entry_count"] == 3
        assert data["total_cost"] > 0


class TestUsageDetailed:
    def test_detailed_empty(self, client, db_session):
        resp = client.get("/api/credits/usage/detailed")
        assert resp.status_code == 200
        assert resp.json() == []

    def test_detailed_with_data(self, client, db_session):
        _seed_usage(db_session, count=2)
        resp = client.get("/api/credits/usage/detailed")
        assert resp.status_code == 200
        entries = resp.json()
        assert len(entries) == 2
        # Should have expected fields
        assert "provider" in entries[0]
        assert "service" in entries[0]
        assert "tokens_input" in entries[0]

    def test_detailed_limit(self, client, db_session):
        _seed_usage(db_session, count=5)
        resp = client.get("/api/credits/usage/detailed?limit=2")
        assert resp.status_code == 200
        assert len(resp.json()) == 2


class TestUsageByProvider:
    def test_by_provider_empty(self, client, db_session):
        resp = client.get("/api/credits/usage/by-provider")
        assert resp.status_code == 200
        assert resp.json() == []

    def test_by_provider_grouped(self, client, db_session):
        _seed_usage(db_session, count=3)
        resp = client.get("/api/credits/usage/by-provider")
        assert resp.status_code == 200
        data = resp.json()
        # All records use "openai" provider, so should be 1 group
        assert len(data) == 1
        assert data[0]["provider"] == "openai"
        assert data[0]["count"] == 3
        assert data[0]["total_tokens_input"] == 600
