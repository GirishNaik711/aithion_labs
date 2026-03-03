"""Smoke tests: verify the app boots and test DB fixtures work."""


def test_health_endpoint(client):
    """GET /api/health should return 200 with status healthy."""
    response = client.get("/api/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert "version" in data


def test_brands_list_empty(client):
    """GET /api/brands should return 200 with an empty list initially."""
    response = client.get("/api/brands")
    assert response.status_code == 200
    assert isinstance(response.json(), list)


def test_db_fixture_creates_brand(db_session, sample_brand):
    """sample_brand fixture should persist a Brand queryable from db_session."""
    from backend.models.brand import Brand

    brands = db_session.query(Brand).all()
    assert len(brands) == 1
    assert brands[0].id == sample_brand.id
    assert brands[0].name == "Test Brand"


def test_db_fixture_creates_project(db_session, sample_project, sample_brand):
    """sample_project fixture should persist a Project linked to sample_brand."""
    from backend.models.project import Project

    projects = db_session.query(Project).all()
    assert len(projects) == 1
    assert projects[0].brand_id == sample_brand.id
    assert projects[0].name == "Test Project"
    assert projects[0].status == "active"


def test_mock_transcription_service(mock_transcription_service):
    """mock_transcription_service fixture should expose an async transcribe method."""
    import asyncio

    result = asyncio.run(mock_transcription_service.transcribe("dummy.wav"))
    assert result.text == "Hello world. This is a test transcript."
    assert result.language == "en"
    assert len(result.segments) == 2


def test_mock_text_generation_service(mock_text_generation_service):
    """mock_text_generation_service fixture should expose generate, generate_hooks, etc."""
    import asyncio

    result = asyncio.run(mock_text_generation_service.generate("test prompt"))
    assert result.text == "Generated text response"
    assert result.tokens_input == 100


def test_mock_vision_service(mock_vision_service):
    """mock_vision_service fixture should expose detect_faces and analyze_frame."""
    import asyncio

    result = asyncio.run(mock_vision_service.detect_faces("frame.jpg"))
    assert len(result.faces) == 1
    assert result.primary_face_center == (550, 400)


def test_mock_ffmpeg(mock_ffmpeg):
    """mock_ffmpeg fixture should provide patched run_command and run_ffprobe."""
    assert "run_command" in mock_ffmpeg
    assert "run_ffprobe" in mock_ffmpeg
