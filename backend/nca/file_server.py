import os
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from backend.config import settings

router = APIRouter(prefix="/files", tags=["File Server"])


@router.get("/{file_path:path}")
async def serve_file(file_path: str):
    """
    Serves local project files so NCA (Docker) can access them via URL.
    Tries: PROJECTS_ROOT_PATH/file_path first, then absolute path.
    """
    # Try relative to projects root first
    full_path = os.path.join(settings.PROJECTS_ROOT_PATH, file_path)
    if os.path.exists(full_path):
        return FileResponse(full_path)

    # Try as absolute path (for files outside projects root)
    if os.path.exists(file_path):
        return FileResponse(file_path)

    # On Windows, the path might have had the colon stripped
    # e.g., /files/C:/Users/... becomes C:/Users/...
    if len(file_path) >= 2 and file_path[1] == ":":
        if os.path.exists(file_path):
            return FileResponse(file_path)

    raise HTTPException(404, f"File not found: {file_path}")