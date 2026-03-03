import os
import re
import shutil
from pathlib import Path
from backend.config import settings


def _slugify(text: str) -> str:
    text = text.lower().strip()
    text = re.sub(r'[^\w\s-]', '', text)
    text = re.sub(r'[\s_]+', '-', text)
    return text


class FileManager:
    def __init__(self):
        self.root = Path(settings.PROJECTS_ROOT_PATH)
        self.root.mkdir(parents=True, exist_ok=True)

    def create_brand_folder(self, brand_name: str) -> Path:
        path = self.root / _slugify(brand_name)
        path.mkdir(parents=True, exist_ok=True)
        # Create config.json placeholder
        config_path = path / "config.json"
        if not config_path.exists():
            config_path.write_text("{}")
        return path

    def create_project_folder(self, brand_name: str, project_name: str) -> Path:
        path = self.root / _slugify(brand_name) / _slugify(project_name)
        for sub in ["source", "clips", "versions", "exports", "metadata"]:
            (path / sub).mkdir(parents=True, exist_ok=True)
        return path

    def get_source_folder(self, brand_name: str, project_name: str) -> Path:
        return self.root / _slugify(brand_name) / _slugify(project_name) / "source"

    def get_clips_folder(self, brand_name: str, project_name: str) -> Path:
        return self.root / _slugify(brand_name) / _slugify(project_name) / "clips"

    def get_exports_folder(self, brand_name: str, project_name: str) -> Path:
        return self.root / _slugify(brand_name) / _slugify(project_name) / "exports"

    def get_metadata_folder(self, brand_name: str, project_name: str) -> Path:
        return self.root / _slugify(brand_name) / _slugify(project_name) / "metadata"

    async def save_uploaded_file(self, file, destination: Path) -> Path:
        destination.parent.mkdir(parents=True, exist_ok=True)
        with open(destination, "wb") as f:
            content = await file.read()
            f.write(content)
        return destination