from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import List

from backend.database import get_db
from backend.models.brand import Brand
from backend.models.brand_preference import BrandPreference
from backend.models.preset import Preset
from backend.schemas.brand import (
    BrandCreate, BrandUpdate, BrandResponse,
    BrandPreferenceUpdate, BrandPreferenceResponse,
)
from backend.schemas.preset import PresetCreate, PresetResponse
from backend.services.storage.file_manager import FileManager

router = APIRouter(prefix="/api/brands", tags=["Brands"])
file_manager = FileManager()


@router.post("", response_model=BrandResponse)
def create_brand(payload: BrandCreate, db: Session = Depends(get_db)):
    brand = Brand(name=payload.name, description=payload.description)
    db.add(brand)
    db.flush()

    prefs = BrandPreference(brand_id=brand.id)
    db.add(prefs)

    file_manager.create_brand_folder(brand.name)

    db.commit()
    db.refresh(brand)
    return brand


@router.get("", response_model=List[BrandResponse])
def list_brands(db: Session = Depends(get_db)):
    return db.query(Brand).all()


@router.get("/{brand_id}", response_model=BrandResponse)
def get_brand(brand_id: str, db: Session = Depends(get_db)):
    brand = db.query(Brand).filter(Brand.id == brand_id).first()
    if not brand:
        raise HTTPException(404, "Brand not found")
    return brand


@router.put("/{brand_id}", response_model=BrandResponse)
def update_brand(brand_id: str, payload: BrandUpdate, db: Session = Depends(get_db)):
    brand = db.query(Brand).filter(Brand.id == brand_id).first()
    if not brand:
        raise HTTPException(404, "Brand not found")
    for key, val in payload.model_dump(exclude_unset=True).items():
        setattr(brand, key, val)
    db.commit()
    db.refresh(brand)
    return brand


@router.delete("/{brand_id}")
def delete_brand(brand_id: str, db: Session = Depends(get_db)):
    brand = db.query(Brand).filter(Brand.id == brand_id).first()
    if not brand:
        raise HTTPException(404, "Brand not found")
    try:
        db.delete(brand)
        db.commit()
    except Exception as e:
        db.rollback()
        raise HTTPException(409, f"Cannot delete brand: {e}")
    return {"detail": "Brand deleted"}


# Preferences
@router.get("/{brand_id}/preferences", response_model=BrandPreferenceResponse)
def get_preferences(brand_id: str, db: Session = Depends(get_db)):
    prefs = db.query(BrandPreference).filter(BrandPreference.brand_id == brand_id).first()
    if not prefs:
        raise HTTPException(404, "Preferences not found")
    return prefs


@router.put("/{brand_id}/preferences", response_model=BrandPreferenceResponse)
def update_preferences(brand_id: str, payload: BrandPreferenceUpdate, db: Session = Depends(get_db)):
    prefs = db.query(BrandPreference).filter(BrandPreference.brand_id == brand_id).first()
    if not prefs:
        raise HTTPException(404, "Preferences not found")
    for key, val in payload.model_dump(exclude_unset=True).items():
        setattr(prefs, key, val)
    db.commit()
    db.refresh(prefs)
    return prefs


# Presets
@router.post("/{brand_id}/presets", response_model=PresetResponse)
def create_preset(brand_id: str, payload: PresetCreate, db: Session = Depends(get_db)):
    brand = db.query(Brand).filter(Brand.id == brand_id).first()
    if not brand:
        raise HTTPException(404, "Brand not found")
    preset = Preset(
        brand_id=brand_id,
        name=payload.name,
        description=payload.description,
        settings=payload.settings,
        is_default=payload.is_default,
    )
    db.add(preset)
    db.commit()
    db.refresh(preset)
    return preset


@router.get("/{brand_id}/presets", response_model=List[PresetResponse])
def list_presets(brand_id: str, db: Session = Depends(get_db)):
    return db.query(Preset).filter(Preset.brand_id == brand_id).all()