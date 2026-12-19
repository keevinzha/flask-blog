from datetime import datetime, timezone

from sqlalchemy.dialects.mysql import MEDIUMTEXT

from app import db


def utc_now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Draft(db.Model):
    """Private working copy and immutable checkpoints. Public pages only query Article."""

    __tablename__ = "drafts"
    id = db.Column(db.String(36), primary_key=True)
    owner_id = db.Column(
        db.Integer, db.ForeignKey("users.id"), nullable=False, index=True
    )
    article_id = db.Column(db.Integer, db.ForeignKey("articles.id"), unique=True)
    article = db.relationship("Article")
    version = db.Column(db.Integer, nullable=False, default=1)
    published_version = db.Column(db.Integer)
    modified = db.Column(db.DateTime, default=utc_now, nullable=False)
    title = db.Column(db.String(256), nullable=False)


class Revision(db.Model):
    __tablename__ = "draft_revisions"
    draft_id = db.Column(db.String(36), db.ForeignKey("drafts.id"), primary_key=True)
    version = db.Column(db.Integer, primary_key=True)
    source = db.Column(db.Text().with_variant(MEDIUMTEXT(), "mysql"), nullable=False)
    properties = db.Column(db.JSON, nullable=False)
    action = db.Column(db.String(32), nullable=False)
    created = db.Column(db.DateTime, default=utc_now, nullable=False)
