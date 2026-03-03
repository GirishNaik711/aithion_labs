import os
from backend.config import settings


def local_path_to_url(file_path: str, host: str = "host.docker.internal", port: int = 8000) -> str:
    """
    Convert a local file path to a URL accessible by NCA running in Docker.
    Docker containers reach the host via 'host.docker.internal'.
    Our file server at /files/ serves files from PROJECTS_ROOT_PATH and absolute paths.
    """
    file_path = file_path.replace("\\", "/")

    # If path is under PROJECTS_ROOT_PATH, make it relative
    root = os.path.abspath(settings.PROJECTS_ROOT_PATH).replace("\\", "/")
    abs_path = os.path.abspath(file_path).replace("\\", "/")

    if abs_path.startswith(root):
        relative = abs_path[len(root):].lstrip("/")
        return f"http://{host}:{port}/files/{relative}"

    # For absolute paths, encode the full path
    # The file server will try to serve absolute paths too
    return f"http://{host}:{port}/files/{abs_path}"