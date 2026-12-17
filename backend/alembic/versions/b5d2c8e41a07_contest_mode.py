"""Separate practice events from rated contests; persist the daily challenge.

Existing contests are backfilled as practice: before this revision every
finished contest fed the rating table, but none were scheduled as rated
events with locked rules, so their results no longer produce ratings.
"""
from alembic import op
import sqlalchemy as sa

revision = "b5d2c8e41a07"
down_revision = "77cfe360c121"


def upgrade():
    op.add_column("contests", sa.Column("mode", sa.String(16), nullable=False, server_default="practice"))
    op.create_check_constraint("ck_contest_mode", "contests", "mode IN ('practice', 'rated')")
    op.create_table("daily_challenges",
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column("problem_id", sa.UUID(), sa.ForeignKey("problems.id", ondelete="CASCADE"), nullable=False))


def downgrade():
    op.drop_table("daily_challenges")
    op.drop_constraint("ck_contest_mode", "contests", type_="check")
    op.drop_column("contests", "mode")
