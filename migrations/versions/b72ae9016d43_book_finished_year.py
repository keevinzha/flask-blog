"""Store the year a book was finished separately from its creation date."""

from alembic import op
import sqlalchemy as sa

revision = "b72ae9016d43"
down_revision = "28d137e65c4a"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("books", sa.Column("finished_year", sa.SmallInteger(), nullable=True))


def downgrade():
    used = sa.text("SELECT 1 FROM books WHERE finished_year IS NOT NULL LIMIT 1")
    if op.get_bind().execute(used).first():
        raise RuntimeError("已保存读完年份，请保留年份列，仅回退应用代码。")
    op.drop_column("books", "finished_year")
