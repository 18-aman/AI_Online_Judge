"""Admin-only similarity leads for contest submissions, with a review log.

Reports reference submissions instead of copying source code.
"""
from alembic import op
import sqlalchemy as sa

revision = "a9e5c3f7d214"
down_revision = "f1c6d2e8b7a4"


def upgrade():
    op.create_table("similarity_reports",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("contest_id", sa.UUID(), sa.ForeignKey("contests.id", ondelete="CASCADE"), nullable=False),
        sa.Column("problem_id", sa.UUID(), sa.ForeignKey("problems.id", ondelete="CASCADE"), nullable=False),
        sa.Column("revision_id", sa.UUID(), sa.ForeignKey("problem_revisions.id")),
        sa.Column("language", sa.String(), nullable=False),
        sa.Column("submission_a", sa.UUID(), sa.ForeignKey("submissions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("submission_b", sa.UUID(), sa.ForeignKey("submissions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("shared", sa.Integer(), nullable=False),
        sa.Column("algorithm", sa.String(32), nullable=False),
        sa.Column("config", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="open"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("status IN ('open', 'dismissed', 'follow-up')", name="ck_similarity_status"))
    op.create_index("ix_similarity_pair", "similarity_reports",
                    ["contest_id", "submission_a", "submission_b", "algorithm"], unique=True)
    op.create_table("similarity_reviews",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("report_id", sa.UUID(), sa.ForeignKey("similarity_reports.id", ondelete="CASCADE"), nullable=False),
        sa.Column("admin_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("action", sa.String(16), nullable=False),
        sa.Column("note", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), nullable=False))
    op.create_index("ix_similarity_reviews_report_id", "similarity_reviews", ["report_id"])


def downgrade():
    op.drop_index("ix_similarity_reviews_report_id", "similarity_reviews")
    op.drop_table("similarity_reviews")
    op.drop_index("ix_similarity_pair", "similarity_reports")
    op.drop_table("similarity_reports")
