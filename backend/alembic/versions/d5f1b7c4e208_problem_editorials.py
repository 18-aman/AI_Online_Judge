"""Problem editorials, shown to a player after they solve the problem."""
from alembic import op
import sqlalchemy as sa

revision = "d5f1b7c4e208"
down_revision = "c3d8e2a6f915"


def upgrade():
    op.add_column("problems", sa.Column("editorial", sa.Text(), nullable=True))


def downgrade():
    op.drop_column("problems", "editorial")
