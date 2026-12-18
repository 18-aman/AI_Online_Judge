import uuid
from datetime import datetime, timezone
from sqlalchemy import Index, Column, String, Text, Float, Integer, ForeignKey, Boolean, DateTime, Enum, JSON
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
import enum
from app.core.database import Base

class Difficulty(str, enum.Enum):
    EASY = "EASY"
    MEDIUM = "MEDIUM"
    HARD = "HARD"

class Topic(Base):
    __tablename__ = "topics"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    name = Column(String(50), unique=True, index=True, nullable=False)

class ProblemTopic(Base):
    __tablename__ = "problem_topics"
    problem_id = Column(UUID(as_uuid=True), ForeignKey("problems.id", ondelete="CASCADE"), primary_key=True)
    topic_id = Column(UUID(as_uuid=True), ForeignKey("topics.id", ondelete="CASCADE"), primary_key=True)

class Problem(Base):
    __tablename__ = "problems"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    archived = Column(Boolean, nullable=False, server_default="false", default=False)
    # Drafts are hidden from players (catalog and problem endpoints) until an admin publishes them,
    # so a problem can be prepared for a rated contest without being seen first.
    published = Column(Boolean, nullable=False, server_default="true", default=True)
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=False)
    difficulty = Column(Enum(Difficulty), nullable=False)
    time_limit = Column(Float, default=1.0) # In seconds
    memory_limit = Column(Integer, default=256) # In MB
    signature_schema = Column(JSON, nullable=True)
    # Markdown explanation of a solution; players see it only after solving the problem.
    editorial = Column(Text, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    
    # Custom Checker / Special Judge
    has_custom_checker = Column(Boolean, default=False)
    checker_code = Column(Text, nullable=True)
    
    # Relationships
    test_cases = relationship("TestCase", back_populates="problem", cascade="all, delete-orphan")
    topics = relationship("Topic", secondary="problem_topics", backref="problems")

class TestCase(Base):
    __test__ = False  # a database model, not a test class: keeps pytest from collecting it
    __tablename__ = "test_cases"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    problem_id = Column(UUID(as_uuid=True), ForeignKey("problems.id", ondelete="CASCADE"), nullable=False)
    __table_args__ = (Index("ix_test_cases_problem_id", "problem_id"),)
    input_data = Column(Text, nullable=False)
    expected_output = Column(Text, nullable=False)
    is_hidden = Column(Boolean, default=False)
    
    problem = relationship("Problem", back_populates="test_cases")
