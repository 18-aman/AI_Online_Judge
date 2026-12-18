"""Recommendation impressions and opens, for offline evaluation of the recommender."""
from alembic import op
import sqlalchemy as sa

revision = "c3d8e2a6f915"
down_revision = "a9e5c3f7d214"


def upgrade():
    op.create_table("recommendation_events",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("user_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("problem_id", sa.UUID(), sa.ForeignKey("problems.id", ondelete="CASCADE"), nullable=False),
        sa.Column("algorithm", sa.String(32), nullable=False),
        sa.Column("rank", sa.Integer(), nullable=False),
        sa.Column("shown_at", sa.DateTime(), nullable=False),
        sa.Column("opened_at", sa.DateTime(), nullable=True))
    op.create_index("ix_recommendation_user_shown", "recommendation_events", ["user_id", "shown_at"])


def downgrade():
    op.drop_index("ix_recommendation_user_shown", table_name="recommendation_events")
    op.drop_table("recommendation_events")
