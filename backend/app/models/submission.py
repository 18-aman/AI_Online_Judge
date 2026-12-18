import uuid
from datetime import datetime
from sqlalchemy import Column, Integer, Index, String, DateTime, ForeignKey, Text, JSON
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from app.core.database import Base
from app.core.clock import utcnow

class ProblemRevision(Base):
    __tablename__ = "problem_revisions"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    problem_id = Column(UUID(as_uuid=True), ForeignKey("problems.id"), nullable=False)
    number = Column(Integer, nullable=False)
    checksum = Column(String(64), nullable=False)
    payload = Column(JSON, nullable=False)
    public_ids = Column(JSON, nullable=False)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    __table_args__ = (Index("ix_problem_version", "problem_id", "number", unique=True),)


class GradingJob:
    revision_id = Column(UUID(as_uuid=True), ForeignKey("problem_revisions.id"))
    runner = Column(JSON)
    status = Column(String, default="PENDING") # PENDING, RUNNING, COMPLETED, FAILED
    attempts = Column(Integer, nullable=False, server_default="0")
    lease_id = Column(UUID(as_uuid=True))
    next_dispatch_at = Column(DateTime)
    verdict = Column(String, nullable=True) # Accepted, Wrong Answer, etc.
    results = Column(JSON, nullable=True) # Detailed test case results

    created_at = Column(DateTime, default=utcnow)


class Submission(GradingJob, Base):
    __tablename__ = "submissions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    problem_id = Column(UUID(as_uuid=True), ForeignKey("problems.id", ondelete="CASCADE"))
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=True) # Optional for now

    contest_id = Column(UUID(as_uuid=True), ForeignKey("contests.id", ondelete="SET NULL"), index=True)
    language = Column(String, nullable=False)
    code = Column(Text, nullable=False)

    __table_args__ = (Index("ix_submission_dispatch", "status", "next_dispatch_at"),
                      # Created by migration fee01254fabc; declared here so autogenerate stays in sync.
                      Index("ix_user_history", "user_id", "problem_id", "created_at"))
    problem = relationship("Problem")


class Rejudge(GradingJob, Base):
    __tablename__ = "rejudges"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    submission_id = Column(UUID(as_uuid=True), ForeignKey("submissions.id", ondelete="CASCADE"), nullable=False)
    requested_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    mode = Column(String, nullable=False)
    __table_args__ = (Index("ix_rejudge_dispatch", "status", "next_dispatch_at"),
                      Index("ix_rejudge_history", "submission_id", "created_at"))
