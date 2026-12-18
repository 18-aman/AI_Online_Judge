import uuid
from datetime import datetime
from sqlalchemy import CheckConstraint, Column, String, Date, DateTime, Float, ForeignKey, Index, Integer, JSON, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from app.core.database import Base
from app.core.clock import utcnow

class Contest(Base):
    __tablename__ = "contests"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    title = Column(String, nullable=False)
    description = Column(String, nullable=True)
    start_time = Column(DateTime, nullable=False)
    end_time = Column(DateTime, nullable=False)
    # "practice" events never affect ratings; "rated" is opt-in when scheduling.
    mode = Column(String(16), nullable=False, default="practice", server_default="practice")
    # Set once, when results and rating changes are recorded. Null means live or provisional.
    finalized_at = Column(DateTime, nullable=True)
    __table_args__ = (CheckConstraint("mode IN ('practice', 'rated')", name="ck_contest_mode"),)

    problems = relationship("ContestProblem", back_populates="contest", cascade="all, delete-orphan")


class ContestProblem(Base):
    __tablename__ = "contest_problems"

    contest_id = Column(UUID(as_uuid=True), ForeignKey("contests.id", ondelete="CASCADE"), primary_key=True)
    problem_id = Column(UUID(as_uuid=True), ForeignKey("problems.id", ondelete="CASCADE"), primary_key=True)
    points = Column(Integer, default=100)
    # Grading data frozen when the contest is scheduled. Null only for contests created before pinning.
    revision_id = Column(UUID(as_uuid=True), ForeignKey("problem_revisions.id"), nullable=True)

    contest = relationship("Contest", back_populates="problems")
    problem = relationship("Problem")


class DailyChallenge(Base):
    """One persisted practice problem per UTC day, so catalog edits cannot change it mid-day."""
    __tablename__ = "daily_challenges"

    day = Column(Date, primary_key=True)
    problem_id = Column(UUID(as_uuid=True), ForeignKey("problems.id", ondelete="CASCADE"), nullable=False)


class ContestResult(Base):
    """Final standings snapshot, written once at finalization and replaced only by a correction."""
    __tablename__ = "contest_results"

    contest_id = Column(UUID(as_uuid=True), ForeignKey("contests.id", ondelete="CASCADE"), primary_key=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    rank = Column(Integer, nullable=False)
    score = Column(Integer, nullable=False)
    penalty = Column(Integer, nullable=False)


class RatingChange(Base):
    """Rating ledger: one row per player per finalized rated contest and algorithm version."""
    __tablename__ = "rating_changes"

    contest_id = Column(UUID(as_uuid=True), ForeignKey("contests.id", ondelete="CASCADE"), primary_key=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    algorithm = Column(String(32), primary_key=True)
    before = Column(Integer, nullable=False)
    after = Column(Integer, nullable=False)
    __table_args__ = (Index("ix_rating_changes_user", "user_id", "algorithm"),)


class ContestAudit(Base):
    """Admin actions on finalized results: forced finalization and corrections."""
    __tablename__ = "contest_audit"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    contest_id = Column(UUID(as_uuid=True), ForeignKey("contests.id", ondelete="CASCADE"), nullable=False, index=True)
    admin_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    action = Column(String(32), nullable=False)
    reason = Column(Text, nullable=False)
    changes = Column(JSON, nullable=False)
    created_at = Column(DateTime, default=utcnow, nullable=False)


class SimilarityReport(Base):
    """An admin-only lead that two contest submissions look alike. Never a moderation decision."""
    __tablename__ = "similarity_reports"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    contest_id = Column(UUID(as_uuid=True), ForeignKey("contests.id", ondelete="CASCADE"), nullable=False)
    problem_id = Column(UUID(as_uuid=True), ForeignKey("problems.id", ondelete="CASCADE"), nullable=False)
    revision_id = Column(UUID(as_uuid=True), ForeignKey("problem_revisions.id"))
    language = Column(String, nullable=False)
    # References, not copies: source stays in submissions and follows its retention.
    submission_a = Column(UUID(as_uuid=True), ForeignKey("submissions.id", ondelete="CASCADE"), nullable=False)
    submission_b = Column(UUID(as_uuid=True), ForeignKey("submissions.id", ondelete="CASCADE"), nullable=False)
    score = Column(Float, nullable=False)
    shared = Column(Integer, nullable=False)
    algorithm = Column(String(32), nullable=False)
    config = Column(JSON, nullable=False)
    status = Column(String(16), nullable=False, default="open", server_default="open")
    created_at = Column(DateTime, default=utcnow, nullable=False)
    __table_args__ = (
        Index("ix_similarity_pair", "contest_id", "submission_a", "submission_b", "algorithm", unique=True),
        CheckConstraint("status IN ('open', 'dismissed', 'follow-up')", name="ck_similarity_status"),
    )


class SimilarityReview(Base):
    """Who viewed, dismissed or flagged a report, and when."""
    __tablename__ = "similarity_reviews"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    report_id = Column(UUID(as_uuid=True), ForeignKey("similarity_reports.id", ondelete="CASCADE"),
                       nullable=False, index=True)
    admin_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    action = Column(String(16), nullable=False)
    note = Column(Text, nullable=False, default="", server_default="")
    created_at = Column(DateTime, default=utcnow, nullable=False)
