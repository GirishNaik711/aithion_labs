from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import List

from backend.database import get_db
from backend.models.brand import Brand
from backend.models.project import Project
from backend.schemas.project import ProjectCreate, ProjectUpdate, ProjectResponse
from backend.services.storage.file_manager import FileManager

router = APIRouter(tags=["Projects"])
file_manager = FileManager()


@router.post("/api/brands/{brand_id}/projects", response_model=ProjectResponse)
def create_project(brand_id: str, payload: ProjectCreate, db: Session = Depends(get_db)):
    brand = db.query(Brand).filter(Brand.id == brand_id).first()
    if not brand:
        raise HTTPException(404, "Brand not found")

    project = Project(brand_id=brand_id, name=payload.name, description=payload.description)
    db.add(project)
    db.flush()

    file_manager.create_project_folder(brand.name, project.name)

    db.commit()
    db.refresh(project)
    return project


@router.get("/api/brands/{brand_id}/projects", response_model=List[ProjectResponse])
def list_projects(brand_id: str, db: Session = Depends(get_db)):
    return db.query(Project).filter(Project.brand_id == brand_id).all()


@router.get("/api/projects/{project_id}", response_model=ProjectResponse)
def get_project(project_id: str, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(404, "Project not found")
    return project


@router.put("/api/projects/{project_id}", response_model=ProjectResponse)
def update_project(project_id: str, payload: ProjectUpdate, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(404, "Project not found")
    for key, val in payload.model_dump(exclude_unset=True).items():
        setattr(project, key, val)
    db.commit()
    db.refresh(project)
    return project


@router.delete("/api/projects/{project_id}")
def delete_project(project_id: str, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(404, "Project not found")
    db.delete(project)
    db.commit()
    return {"detail": "Project deleted"}