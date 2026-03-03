import uuid
from datetime import UTC, datetime
from sqlalchemy.orm import Session
from backend.models.api_usage import APIUsage


class CreditMonitor:
    def __init__(self, db: Session):
        self.db = db

    def log_usage(
        self,
        provider: str,
        service: str,
        model: str,
        tokens_input: int = 0,
        tokens_output: int = 0,
        estimated_cost: float = 0.0,
        source_video_id: str = None,
        clip_id: str = None,
    ):
        usage = APIUsage(
            id=str(uuid.uuid4()),
            provider=provider,
            service=service,
            model=model,
            tokens_input=tokens_input,
            tokens_output=tokens_output,
            estimated_cost=estimated_cost,
            source_video_id=source_video_id,
            clip_id=clip_id,
            created_at=datetime.now(UTC),
        )
        self.db.add(usage)
        self.db.commit()
        return usage