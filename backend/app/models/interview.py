import uuid

from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID

from app.core.clock import utcnow
from app.core.database import Base


class InterviewSession(Base):
    """One mock-interview round, saved as it progresses so a reload can resume it.

    status: open (in progress), complete (feedback given) or abandoned (reset or replaced).
    question_kind / feedback_kind follow the interview API: prompt, question or estimate.
    """
    __tablename__ = "interview_sessions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    problem_id = Column(UUID(as_uuid=True), ForeignKey("problems.id", ondelete="CASCADE"), nullable=False)
    minutes = Column(Integer, nullable=False)
    started_at = Column(DateTime, default=utcnow, nullable=False)
    status = Column(String(16), nullable=False, default="open", server_default="open")
    plan = Column(Text, nullable=False, default="", server_default="")
    submission_id = Column(UUID(as_uuid=True), ForeignKey("submissions.id", ondelete="SET NULL"))
    question = Column(Text)
    question_kind = Column(String(16))
    question_mode = Column(String(120))
    answer = Column(Text, nullable=False, default="", server_default="")
    feedback = Column(Text)
    feedback_kind = Column(String(16))
    feedback_mode = Column(String(120))
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)
    __table_args__ = (CheckConstraint("status IN ('open', 'complete', 'abandoned')", name="ck_interview_status"),
                      Index("ix_interview_user_problem", "user_id", "problem_id", "status"))
