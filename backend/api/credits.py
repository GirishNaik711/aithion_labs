from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import func

from backend.database import get_db
from backend.models.api_usage import APIUsage
from backend.schemas.credits import (
    CreditUsageResponse,
    CreditUsageDetailResponse,
    CreditUsageByProviderResponse,
)
from typing import List

router = APIRouter(prefix="/api/credits", tags=["Credits"])


@router.get("/usage", response_model=CreditUsageResponse)
def get_usage_summary(db: Session = Depends(get_db)):
    result = db.query(
        func.coalesce(func.sum(APIUsage.estimated_cost), 0),
        func.coalesce(func.sum(APIUsage.tokens_input), 0),
        func.coalesce(func.sum(APIUsage.tokens_output), 0),
        func.count(APIUsage.id),
    ).first()

    return CreditUsageResponse(
        total_cost=float(result[0]),
        total_tokens_input=int(result[1]),
        total_tokens_output=int(result[2]),
        entry_count=int(result[3]),
    )


@router.get("/usage/detailed", response_model=List[CreditUsageDetailResponse])
def get_usage_detailed(limit: int = 100, db: Session = Depends(get_db)):
    return db.query(APIUsage).order_by(APIUsage.created_at.desc()).limit(limit).all()


@router.get("/usage/by-provider", response_model=List[CreditUsageByProviderResponse])
def get_usage_by_provider(db: Session = Depends(get_db)):
    results = db.query(
        APIUsage.provider,
        func.sum(APIUsage.estimated_cost),
        func.sum(APIUsage.tokens_input),
        func.sum(APIUsage.tokens_output),
        func.count(APIUsage.id),
    ).group_by(APIUsage.provider).all()

    return [
        CreditUsageByProviderResponse(
            provider=r[0],
            total_cost=float(r[1]),
            total_tokens_input=int(r[2]),
            total_tokens_output=int(r[3]),
            count=int(r[4]),
        )
        for r in results
    ]