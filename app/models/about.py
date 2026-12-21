# -*- coding: utf-8 -*-
"""
@Time ： 2026/5/4 08:31
@Auth ： keevinzha
@File ：about.py
@IDE ：PyCharm
"""
import re

from app import db


# Only these WeRead cover paths have matching small and large variants.
_WEREAD_COVER = re.compile(
    r"(https://(?:cdn\.weread\.qq\.com/weread|wfqqreader-1252317822\.image\.myqcloud\.com)"
    r"/cover/\d+/[\w-]+/)(?:s|t9)_([\w-]+\.jpg)"
)


def cover_urls(url):
    """Return the preferred image and a fallback, leaving custom URLs untouched."""
    match = _WEREAD_COVER.fullmatch(url or "")
    if not match:
        return url, None
    path, filename = match.groups()
    return path + "t9_" + filename, path + "s_" + filename


class Book(db.Model):
    __tablename__ = 'books'

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(128), nullable=False)
    author = db.Column(db.String(64))
    cover = db.Column(db.String(256))
    url = db.Column(db.String(256))
    note_series_id = db.Column(db.Integer, db.ForeignKey('series.id'), nullable=True)
    note_series = db.relationship('Series', backref='book', foreign_keys=[note_series_id])
    note_article_id = db.Column(db.Integer, db.ForeignKey('articles.id'), nullable=True)
    note_article = db.relationship('Article', backref='book', foreign_keys=[note_article_id])
    is_reading = db.Column(db.Boolean, default=True)
    finished_year = db.Column(db.SmallInteger, nullable=True)
    created_at = db.Column(db.DateTime, default=db.func.now())

    @property
    def cover_images(self):
        return cover_urls(self.cover)


class Project(db.Model):
    __tablename__ = 'projects'

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(128), nullable=False)
    description = db.Column(db.Text)
    url = db.Column(db.String(256))
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=db.func.now())