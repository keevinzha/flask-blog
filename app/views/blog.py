# -*- coding: utf-8 -*-
"""
@Time ： 2026/5/3 16:05
@Auth ： keevinzha
@File ：blog.py
@IDE ：PyCharm
"""

from flask import abort, Blueprint, render_template, request
from sqlalchemy.orm import defer
from app import db
from app.models import Article, Category, Tag, Series
from app.models.article_activity import ArticleActivity
from app.catalog import public, feed, chapters, indexes, related_articles, TOOLS
from app.utils import render_markdown

blog = Blueprint("blog", __name__)


def get_sidebar():
    return indexes()[:2]


class SimplePagination:
    def __init__(self, items, page, per_page, total):
        self.items = items
        self.page = page
        self.per_page = per_page
        self.total = total
        self.pages = max(1, (total + per_page - 1) // per_page)
        self.has_prev = page > 1
        self.has_next = page < self.pages
        self.prev_num = page - 1
        self.next_num = page + 1

    def iter_pages(self, left_edge=1, right_edge=1, left_current=2, right_current=2):
        last = 0
        for num in range(1, self.pages + 1):
            if (
                num <= left_edge
                or (self.page - left_current - 1 < num < self.page + right_current)
                or num > self.pages - right_edge
            ):
                if last + 1 != num:
                    yield None
                yield num
                last = num


@blog.route("/")
def index():
    page = request.args.get("page", 1, type=int)
    per_page = 10
    if page < 1:
        abort(404)

    categories, tags, available = indexes()
    all_series_list = [s for s in available if s.is_recommended]
    standalone = (
        public()
        .options(defer(Article.content))
        .filter(
            Article.series_id.is_(None)
            | Article.series_id.not_in([s.id for s in all_series_list])
        )
        .all()
    )

    items = sorted(
        [(a.created_at, a) for a in standalone]
        + [(s.created_at, s) for s in all_series_list],
        key=lambda x: x[0],
        reverse=True,
    )
    items = [obj for _, obj in items]

    total = len(items)
    if page > 1 and (page - 1) * per_page >= total:
        abort(404)
    offset = (page - 1) * per_page
    page_items = items[offset : offset + per_page]

    pagination = SimplePagination(page_items, page, per_page, total)
    return render_template(
        "post_list.html",
        posts=page_items,
        pagination=pagination,
        all_categories=categories,
        all_tags=tags,
    )


@blog.route("/<slug>")
def article_detail(slug):
    article = public().filter_by(slug=slug).first_or_404()
    if article.slug != slug:
        abort(404)
    if request.method == "GET":
        # Keep the public modification date independent of page views.
        db.session.execute(
            db.update(Article)
            .where(Article.id == article.id)
            .values(view_count=Article.view_count + 1, updated_at=Article.updated_at)
        )
        ArticleActivity.record(article.id)
        db.session.commit()
    content, toc = render_markdown(article.content, article.title)
    rows = feed(article.section).all() if article.section else [article]

    def neighbours(items):
        i = items.index(article)
        return (
            items[i - 1] if i else None,
            items[i + 1] if i + 1 < len(items) else None,
        )

    series_posts = (
        chapters(public(article.section).filter_by(series_id=article.series_id)).all()
        if article.series_id
        else []
    )
    return render_template(
        "post_detail.html",
        post=article,
        active=article.section,
        content_html=content,
        toc_html=toc,
        series_posts=series_posts,
        chronological=neighbours(rows[::-1]),
        chapter=neighbours(series_posts) if series_posts else (None, None),
        related=related_articles(article, rows),
        all_categories=indexes(article.section)[0] if article.section else [],
        tools=[t for t in TOOLS if t.get("related") == article.slug],
    )


@blog.route("/category/<slug>")
def category(slug):
    cat = Category.query.filter_by(slug=slug).first_or_404()
    if not cat.articles.filter_by(is_published=True).first():
        abort(404)
    page = request.args.get("page", 1, type=int)
    pagination = (
        cat.articles.filter_by(is_published=True)
        .order_by(Article.created_at.desc())
        .paginate(page=page, per_page=10)
    )
    categories, tags = get_sidebar()
    return render_template(
        "post_list.html",
        posts=pagination.items,
        pagination=pagination,
        all_categories=categories,
        all_tags=tags,
        current_category=cat,
    )


@blog.route("/tag/<slug>")
def tag(slug):
    t = Tag.query.filter_by(slug=slug).first_or_404()
    if not t.articles.filter_by(is_published=True).first():
        abort(404)
    page = request.args.get("page", 1, type=int)
    pagination = (
        t.articles.filter_by(is_published=True)
        .order_by(Article.created_at.desc())
        .paginate(page=page, per_page=10)
    )
    categories, tags = get_sidebar()
    return render_template(
        "post_list.html",
        posts=pagination.items,
        pagination=pagination,
        all_categories=categories,
        all_tags=tags,
        current_tag=t.name,
    )


@blog.route("/series/<slug>")
def series(slug):
    s = Series.query.filter_by(slug=slug).first_or_404()
    if not s.articles.filter_by(is_published=True).first():
        abort(404)
    page = request.args.get("page", 1, type=int)
    pagination = chapters(public().filter_by(series_id=s.id)).paginate(
        page=page, per_page=10
    )
    categories, tags = get_sidebar()
    return render_template(
        "post_list.html",
        posts=pagination.items,
        pagination=pagination,
        all_categories=categories,
        all_tags=tags,
        current_series=s,
        active=pagination.items[0].section if pagination.items else None,
    )
