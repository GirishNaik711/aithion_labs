import uuid
from datetime import UTC, datetime
from sqlalchemy import Column, Text, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from backend.database import Base


class WorkflowStep(Base):
    __tablename__ = "workflow_steps"

    id = Column(Text, primary_key=True, default=lambda: str(uuid.uuid4()))
    workflow_id = Column(Text, ForeignKey("workflows.id", ondelete="CASCADE"), nullable=False)

    stage = Column(Text, nullable=False)
    status = Column(Text, default="pending")

    input_data = Column(Text)
    output_data = Column(Text)
    error_message = Column(Text)

    started_at = Column(DateTime)
    completed_at = Column(DateTime)

    created_at = Column(DateTime, default=lambda: datetime.now(UTC))

    # Relationships
    workflow = relationship("Workflow", back_populates="steps")