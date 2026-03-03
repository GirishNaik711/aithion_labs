from backend.api.brands import router as brands_router
from backend.api.projects import router as projects_router
from backend.api.videos import router as videos_router
from backend.api.workflows import router as workflows_router
from backend.api.clips import router as clips_router
from backend.api.credits import router as credits_router
from backend.api.recording_sessions import router as recording_sessions_router

all_routers = [
    brands_router,
    projects_router,
    videos_router,
    workflows_router,
    clips_router,
    credits_router,
    recording_sessions_router,
]