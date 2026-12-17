"""Track outstanding submissions across broker and worker restarts."""
from alembic import op
import sqlalchemy as sa

revision = "23a49bd3f011"
down_revision = "fee01254fabc"


def upgrade():
    op.add_column("submissions", sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("submissions", sa.Column("lease_id", sa.UUID()))
    op.add_column("submissions", sa.Column("next_dispatch_at", sa.DateTime()))
    op.execute("UPDATE submissions SET next_dispatch_at = CURRENT_TIMESTAMP AT TIME ZONE 'UTC' "
               "WHERE status IN ('PENDING','RUNNING')")
    op.create_index("ix_submission_dispatch", "submissions", ["status", "next_dispatch_at"])
    op.create_index("ix_test_cases_problem_id", "test_cases", ["problem_id"])


def downgrade():
    op.drop_index("ix_test_cases_problem_id", table_name="test_cases")
    op.drop_index("ix_submission_dispatch", table_name="submissions")
    for column in ("attempts", "lease_id", "next_dispatch_at"):
        op.drop_column("submissions", column)
