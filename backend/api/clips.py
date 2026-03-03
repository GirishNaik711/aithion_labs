from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import List

from backend.database import get_db
from backend.models.clip import Clip
from backend.models.clip_variant import ClipVariant
from backend.schemas.clip import ClipUpdate, ClipResponse, ClipVariantResponse

router = APIRouter(prefix="/api/clips", tags=["Clips"])


@router.get("/{clip_id}", response_model=ClipResponse)
def get_clip(clip_id: str, db: Session = Depends(get_db)):
    clip = db.query(Clip).filter(Clip.id == clip_id).first()
    if not clip:
        raise HTTPException(404, "Clip not found")
    return clip


@router.put("/{clip_id}", response_model=ClipResponse)
def update_clip(clip_id: str, payload: ClipUpdate, db: Session = Depends(get_db)):
    clip = db.query(Clip).filter(Clip.id == clip_id).first()
    if not clip:
        raise HTTPException(404, "Clip not found")
    for key, val in payload.model_dump(exclude_unset=True).items():
        setattr(clip, key, val)
    db.commit()
    db.refresh(clip)
    return clip


@router.get("/{clip_id}/variants", response_model=List[ClipVariantResponse])
def get_clip_variants(clip_id: str, db: Session = Depends(get_db)):
    return db.query(ClipVariant).filter(ClipVariant.clip_id == clip_id).all()


@router.post("/{clip_id}/approve", response_model=ClipResponse)
def approve_clip(clip_id: str, db: Session = Depends(get_db)):
    clip = db.query(Clip).filter(Clip.id == clip_id).first()
    if not clip:
        raise HTTPException(404, "Clip not found")
    clip.status = "approved"
    clip.hook_approved = True
    db.commit()
    db.refresh(clip)
    return clip


@router.post("/{clip_id}/reject", response_model=ClipResponse)
def reject_clip(clip_id: str, db: Session = Depends(get_db)):
    clip = db.query(Clip).filter(Clip.id == clip_id).first()
    if not clip:
        raise HTTPException(404, "Clip not found")
    clip.status = "rejected"
    db.commit()
    db.refresh(clip)
    return clip