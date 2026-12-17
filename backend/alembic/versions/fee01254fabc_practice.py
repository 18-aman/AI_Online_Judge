"""Track contest entries, history and comments."""
from alembic import op
import sqlalchemy as sa

revision = "fee01254fabc"
down_revision = "1e4a7cb21f23"


def upgrade():
    op.add_column("submissions", sa.Column("contest_id", sa.UUID(), sa.ForeignKey("contests.id", ondelete="SET NULL")))
    op.create_index("ix_submissions_contest_id", "submissions", ["contest_id"])
    op.create_index("ix_user_history", "submissions", ["user_id", "problem_id", "created_at"])
    op.create_table("comments",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("problem_id", sa.UUID(), sa.ForeignKey("problems.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False))
    op.create_index("ix_comments_problem_id", "comments", ["problem_id"])


def downgrade():
    op.drop_table("comments")
    op.drop_index("ix_user_history", table_name="submissions")
    op.drop_index("ix_submissions_contest_id", table_name="submissions")
    op.drop_column("submissions", "contest_id")
