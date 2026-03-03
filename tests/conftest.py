import uuid
from datetime import UTC, datetime
from typing import List, Optional
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.database import Base, get_db
from backend.main import app
from backend.models.brand import Brand
from backend.models.project import Project
from backend.services.ai.base import (
    FaceDetectionResult,
    TextGenerationResult,
    TextGenerationService,
    TranscriptionService,
    TranscriptResult,
    TranscriptSegment,
    VisionService,
)
from backend.nca.ffmpeg_wrapper import FFmpegWrapper


# ---------------------------------------------------------------------------
# Database fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def db_session():
    """In-memory SQLite session with all tables created."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    # Enable foreign keys for SQLite (mirrors production behaviour)
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()




    # Import all models so Base.metadata knows every table
    import backend.models  # noqa
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()
    engine.dispose()


@pytest.fixture
def client(db_session):
    """FastAPI TestClient wired to the in-memory test database."""
    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# AI service mock fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def mock_transcription_service():
    """Mock implementing TranscriptionService ABC."""
    service = MagicMock(spec=TranscriptionService)
    service.transcribe = AsyncMock(return_value=TranscriptResult(
        text="Hello world. This is a test transcript.",
        language="en",
        segments=[
            TranscriptSegment(start=0.0, end=2.0, text="Hello world."),
            TranscriptSegment(start=2.0, end=5.0, text="This is a test transcript."),
        ],
        srt_content=(
            "1\n00:00:00,000 --> 00:00:02,000\nHello world.\n\n"
            "2\n00:00:02,000 --> 00:00:05,000\nThis is a test transcript.\n"
        ),
    ))
    return service


@pytest.fixture
def mock_text_generation_service():
    """Mock implementing TextGenerationService ABC."""
    service = MagicMock(spec=TextGenerationService)
    service.generate = AsyncMock(return_value=TextGenerationResult(
        text="Generated text response",
        tokens_input=100,
        tokens_output=50,
    ))
    service.generate_hooks = AsyncMock(return_value=[
        "Hook line 1",
        "Hook line 2",
        "Hook line 3",
    ])
    service.generate_captions = AsyncMock(return_value="Generated caption text")
    service.recommend_clips = AsyncMock(return_value=[
        {
            "title": "Test Clip",
            "start": 0.0,
            "end": 30.0,
            "reason": "Interesting segment",
        }
    ])
    return service


@pytest.fixture
def mock_vision_service():
    """Mock implementing VisionService ABC."""
    service = MagicMock(spec=VisionService)
    service.detect_faces = AsyncMock(return_value=FaceDetectionResult(
        faces=[
            {"x": 450, "y": 300, "width": 200, "height": 200, "confidence": 0.95}
        ],
        primary_face_center=(550, 400),
    ))
    service.analyze_frame = AsyncMock(return_value="A person speaking into a microphone")
    return service


# ---------------------------------------------------------------------------
# FFmpeg mock fixture
# ---------------------------------------------------------------------------

@pytest.fixture
def mock_ffmpeg():
    """Patch FFmpegWrapper.run_command and run_ffprobe to return success."""
    with patch.object(FFmpegWrapper, "run_command", new_callable=AsyncMock, return_value="") as mock_cmd:
        with patch.object(FFmpegWrapper, "run_ffprobe", new_callable=AsyncMock, return_value="{}") as mock_probe:
            yield {"run_command": mock_cmd, "run_ffprobe": mock_probe}


# ---------------------------------------------------------------------------
# Sample data fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def sample_brand(db_session):
    """Create and return a Brand persisted in the test DB."""
    brand = Brand(
        id=str(uuid.uuid4()),
        name="Test Brand",
        description="A brand used for testing",
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    db_session.add(brand)
    db_session.commit()
    db_session.refresh(brand)
    return brand


@pytest.fixture
def sample_project(db_session, sample_brand):
    """Create and return a Project linked to sample_brand in the test DB."""
    project = Project(
        id=str(uuid.uuid4()),
        brand_id=sample_brand.id,
        name="Test Project",
        description="A project used for testing",
        status="active",
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    db_session.add(project)
    db_session.commit()
    db_session.refresh(project)
    return project
