import uuid
from datetime import datetime

from sqlalchemy import Column, DateTime, ForeignKey, Index, Integer, String
from sqlalchemy.dialects.postgresql import UUID

from app.core.database import Base
from app.core.clock import utcnow


class RecommendationEvent(Base):
    """One recommendation shown to a player, and whether they opened it.

    Attempts and solves are not copied here: evaluation joins submissions made after
    shown_at, so verdict corrections stay authoritative.
    """
    __tablename__ = "recommendation_events"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    problem_id = Column(UUID(as_uuid=True), ForeignKey("problems.id", ondelete="CASCADE"), nullable=False)
    algorithm = Column(String(32), nullable=False)
    rank = Column(Integer, nullable=False)
    shown_at = Column(DateTime, default=utcnow, nullable=False)
    opened_at = Column(DateTime, nullable=True)
    __table_args__ = (Index("ix_recommendation_user_shown", "user_id", "shown_at"),)
