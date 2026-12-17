"""Persist final contest results, a rating ledger and an audit trail.

Ratings were previously recomputed from every finished contest on each read.
After this revision they come from rating_changes, written once when a rated
contest is finalized. No contest is finalized by the migration itself: the
dispatcher finalizes ended contests on its next pass.
"""
from alembic import op
import sqlalchemy as sa

revision = "e4b8a1d6c392"
down_revision = "d7a3f9c25e18"


def upgrade():
    op.add_column("contests", sa.Column("finalized_at", sa.DateTime(), nullable=True))
    op.create_table("contest_results",
        sa.Column("contest_id", sa.UUID(), sa.ForeignKey("contests.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("user_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("rank", sa.Integer(), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("penalty", sa.Integer(), nullable=False))
    op.create_table("rating_changes",
        sa.Column("contest_id", sa.UUID(), sa.ForeignKey("contests.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("user_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("algorithm", sa.String(32), primary_key=True),
        sa.Column("before", sa.Integer(), nullable=False),
        sa.Column("after", sa.Integer(), nullable=False))
    op.create_index("ix_rating_changes_user", "rating_changes", ["user_id", "algorithm"])
    op.create_table("contest_audit",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("contest_id", sa.UUID(), sa.ForeignKey("contests.id", ondelete="CASCADE"), nullable=False),
        sa.Column("admin_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("action", sa.String(32), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("changes", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False))
    op.create_index("ix_contest_audit_contest_id", "contest_audit", ["contest_id"])


def downgrade():
    op.drop_index("ix_contest_audit_contest_id", "contest_audit")
    op.drop_table("contest_audit")
    op.drop_index("ix_rating_changes_user", "rating_changes")
    op.drop_table("rating_changes")
    op.drop_table("contest_results")
    op.drop_column("contests", "finalized_at")
