"""Add problem signatures and checker settings, including manually upgraded databases."""
from alembic import op
import sqlalchemy as sa

revision = "1e4a7cb21f23"
down_revision = "00792ac797b4"


def upgrade():
    op.add_column("problems", sa.Column("signature_schema", sa.JSON()), if_not_exists=True)
    op.add_column("problems", sa.Column("has_custom_checker", sa.Boolean(), server_default=sa.false()), if_not_exists=True)
    op.add_column("problems", sa.Column("checker_code", sa.Text()), if_not_exists=True)


def downgrade():
    for name in ("checker_code", "has_custom_checker", "signature_schema"):
        op.drop_column("problems", name)
