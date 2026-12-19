"""Versioned homepage settings shared across workers."""

from app import db


class HomepageCopy(db.Model):
    __tablename__ = "homepage_copy"

    # Each form has its own row so edits to one never invalidate the other.
    INTRODUCTIONS = 1
    HEADER_CAT = 2

    id = db.Column(db.Integer, primary_key=True, autoincrement=False)
    version = db.Column(db.Integer, nullable=False)
    overrides = db.Column(db.JSON, nullable=False)
    __mapper_args__ = {"version_id_col": version}
