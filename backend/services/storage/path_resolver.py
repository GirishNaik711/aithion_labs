import re
from pathlib import Path
from backend.config import settings


def _slugify(text: str) -> str:
    text = text.lower().strip()
    text = re.sub(r'[^\w\s-]', '', text)
    text = re.sub(r'[\s_]+', '-', text)
    return text


class PathResolver:
    def __init__(self):
        self.root = Path(settings.PROJECTS_ROOT_PATH)

    def resolve_brand_path(self, brand_name: str) -> Path:
        return self.root / _slugify(brand_name)

    def resolve_project_path(self, brand_name: str, project_name: str) -> Path:
        return self.root / _slugify(brand_name) / _slugify(project_name)

    def resolve_clip_path(self, brand_name: str, project_name: str, clip_id: str, variant_type: str) -> Path:
        return (
            self.root / _slugify(brand_name) / _slugify(project_name)
            / "clips" / clip_id / f"{variant_type}.mp4"
        )

    def resolve_export_path(self, brand_name: str, project_name: str, filename: str) -> Path:
        return (
            self.root / _slugify(brand_name) / _slugify(project_name)
            / "exports" / filename
        )