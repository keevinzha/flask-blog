"""Public browsing metadata and private, versioned writing."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.mysql import MEDIUMTEXT

revision = "c382ba7f820d"
down_revision = "1ccea247d32d"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("articles", sa.Column("section", sa.String(16)))
    op.add_column("articles", sa.Column("topic", sa.String(64)))
    op.create_table(
        "article_books",
        sa.Column(
            "article_id", sa.Integer, sa.ForeignKey("articles.id"), primary_key=True
        ),
        sa.Column("book_id", sa.Integer, sa.ForeignKey("books.id"), primary_key=True),
    )
    op.create_table(
        "drafts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "owner_id",
            sa.Integer,
            sa.ForeignKey("users.id"),
            index=True,
            nullable=False,
        ),
        sa.Column("article_id", sa.Integer, sa.ForeignKey("articles.id"), unique=True),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("published_version", sa.Integer),
        sa.Column("modified", sa.DateTime, nullable=False),
        sa.Column("title", sa.String(256), nullable=False),
    )
    op.create_table(
        "draft_revisions",
        sa.Column(
            "draft_id", sa.String(36), sa.ForeignKey("drafts.id"), primary_key=True
        ),
        sa.Column("version", sa.Integer, primary_key=True),
        sa.Column(
            "source", sa.Text().with_variant(MEDIUMTEXT(), "mysql"), nullable=False
        ),
        sa.Column("properties", sa.JSON, nullable=False),
        sa.Column("action", sa.String(32), nullable=False),
        sa.Column("created", sa.DateTime, nullable=False),
    )


def downgrade():
    # An old application can run against the additive schema. Never lose new writing.
    conn = op.get_bind()
    for table in (
        "drafts",
        "article_books",
        "articles WHERE section IS NOT NULL OR topic IS NOT NULL",
    ):
        if conn.execute(sa.text("SELECT 1 FROM " + table + " LIMIT 1")).first():
            raise RuntimeError("存在写作或板块数据，请保留扩展表，仅回退应用代码。")
    op.drop_table("draft_revisions")
    op.drop_table("drafts")
    op.drop_table("article_books")
    op.drop_column("articles", "topic")
    op.drop_column("articles", "section")
