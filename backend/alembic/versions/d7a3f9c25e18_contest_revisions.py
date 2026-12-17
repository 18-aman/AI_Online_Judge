"""Pin each contest problem to the problem revision captured at scheduling.

Existing rows keep a null revision and fall back to capturing the current
revision at submission time, which is how they were graded before.
"""
from alembic import op
import sqlalchemy as sa

revision = "d7a3f9c25e18"
down_revision = "b5d2c8e41a07"


def upgrade():
    op.add_column("contest_problems", sa.Column("revision_id", sa.UUID(), nullable=True))
    op.create_foreign_key("fk_contest_problem_revision", "contest_problems", "problem_revisions",
                          ["revision_id"], ["id"])


def downgrade():
    op.drop_constraint("fk_contest_problem_revision", "contest_problems", type_="foreignkey")
    op.drop_column("contest_problems", "revision_id")
