"""Record grading inputs and separate non-scoring rejudges."""
from alembic import op
import sqlalchemy as sa

revision = "77cfe360c121"
down_revision = "23a49bd3f011"


def upgrade():
    op.add_column("problems", sa.Column("archived", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_table("problem_revisions",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("problem_id", sa.UUID(), sa.ForeignKey("problems.id"), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("checksum", sa.String(64), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("public_ids", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False))
    op.create_index("ix_problem_version", "problem_revisions", ["problem_id", "number"], unique=True)
    op.add_column("submissions", sa.Column("revision_id", sa.UUID(), sa.ForeignKey("problem_revisions.id")))
    op.add_column("submissions", sa.Column("runner", sa.JSON()))
    op.create_table("rejudges",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("submission_id", sa.UUID(), sa.ForeignKey("submissions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("requested_by", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("mode", sa.String(), nullable=False),
        sa.Column("revision_id", sa.UUID(), sa.ForeignKey("problem_revisions.id")),
        sa.Column("runner", sa.JSON()),
        sa.Column("status", sa.String()), sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("lease_id", sa.UUID()), sa.Column("next_dispatch_at", sa.DateTime()),
        sa.Column("verdict", sa.String()), sa.Column("results", sa.JSON()), sa.Column("created_at", sa.DateTime()))
    op.create_index("ix_rejudge_dispatch", "rejudges", ["status", "next_dispatch_at"])
    op.create_index("ix_rejudge_history", "rejudges", ["submission_id", "created_at"])


def downgrade():
    op.drop_table("rejudges")
    op.drop_column("submissions", "runner")
    op.drop_column("submissions", "revision_id")
    op.drop_table("problem_revisions")
    op.drop_column("problems", "archived")
