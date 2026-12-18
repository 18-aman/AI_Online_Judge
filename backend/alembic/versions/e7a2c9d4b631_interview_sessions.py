"""Saved mock-interview rounds, so a reload resumes the timer, answers and feedback."""
from alembic import op
import sqlalchemy as sa

revision = "e7a2c9d4b631"
down_revision = "d5f1b7c4e208"


def upgrade():
    op.create_table("interview_sessions",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("user_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("problem_id", sa.UUID(), sa.ForeignKey("problems.id", ondelete="CASCADE"), nullable=False),
        sa.Column("minutes", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="open"),
        sa.Column("plan", sa.Text(), nullable=False, server_default=""),
        sa.Column("submission_id", sa.UUID(), sa.ForeignKey("submissions.id", ondelete="SET NULL")),
        sa.Column("question", sa.Text()),
        sa.Column("question_kind", sa.String(16)),
        sa.Column("question_mode", sa.String(120)),
        sa.Column("answer", sa.Text(), nullable=False, server_default=""),
        sa.Column("feedback", sa.Text()),
        sa.Column("feedback_kind", sa.String(16)),
        sa.Column("feedback_mode", sa.String(120)),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("status IN ('open', 'complete', 'abandoned')", name="ck_interview_status"))
    op.create_index("ix_interview_user_problem", "interview_sessions", ["user_id", "problem_id", "status"])


def downgrade():
    op.drop_index("ix_interview_user_problem", table_name="interview_sessions")
    op.drop_table("interview_sessions")
