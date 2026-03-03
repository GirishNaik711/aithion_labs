import logging
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager

from backend.config import settings
from backend.database import init_db
from backend.api import all_routers
from backend.nca.file_server import router as file_server_router

logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO),
    format="%(levelname)s:%(name)s:%(message)s",
)

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield

app = FastAPI(
    title="Aithon Content Operations Platform",
    description="AI-powered video content operations platform",
    version="0.1.0",
    lifespan=lifespan,
)

# CORS
origins = [o.strip() for o in settings.ALLOWED_ORIGINS.split(",")]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Ensure directories exist
os.makedirs(settings.PROJECTS_ROOT_PATH, exist_ok=True)
os.makedirs("data", exist_ok=True)

# Register all routers
for router in all_routers:
    app.include_router(router)


app.include_router(file_server_router)

@app.get("/api/health")
async def health_check():
    return {"status": "healthy", "version": "0.1.0"}
