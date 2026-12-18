import uuid
from datetime import datetime
from sqlalchemy import Column, DateTime, ForeignKey, Text, UUID
from app.core.database import Base
from app.core.clock import utcnow


class Comment(Base):
    __tablename__ = "comments"
    id = Column(UUID, primary_key=True, default=uuid.uuid4)
    problem_id = Column(UUID, ForeignKey("problems.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(UUID, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    body = Column(Text, nullable=False)
    created_at = Column(DateTime, default=utcnow, nullable=False)
