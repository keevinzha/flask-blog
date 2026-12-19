"""Editable homepage and section introductions."""

from alembic import op
import sqlalchemy as sa

revision = "28d137e65c4a"
down_revision = "c382ba7f820d"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "homepage_copy",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("overrides", sa.JSON(), nullable=False),
    )


def downgrade():
    if op.get_bind().execute(sa.text("SELECT 1 FROM homepage_copy LIMIT 1")).first():
        raise RuntimeError("已保存首页文案，请保留文案表，仅回退应用代码。")
    op.drop_table("homepage_copy")
