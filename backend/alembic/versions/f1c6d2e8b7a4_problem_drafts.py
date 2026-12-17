"""Let admins keep a problem as an unlisted draft. Existing problems stay published."""
from alembic import op
import sqlalchemy as sa

revision = "f1c6d2e8b7a4"
down_revision = "e4b8a1d6c392"


def upgrade():
    op.add_column("problems", sa.Column("published", sa.Boolean(), nullable=False, server_default=sa.true()))


def downgrade():
    op.drop_column("problems", "published")
