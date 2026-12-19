# -*- coding: utf-8 -*-
"""
@Time ： 2026/5/3 16:05
@Auth ： keevinzha
@File ：blog.py
@IDE ：PyCharm
"""

from flask import abort, Blueprint, render_template, request
from app import db
from app.models import Article, Category, Tag, Series
from app.models.article_activity import ArticleActivity
from app.catalog import public, feed, chapters, indexes, related_articles, TOOLS
from app.utils import render_markdown

blog = Blueprint("blog", __name__)


def get_sidebar():
    return indexes()[:2]


@blog.route("/")
def index():
    page = request.args.get("page", 1, type=int)
    pagination = feed().paginate(page=page, per_page=10)
    categories, tags = get_sidebar()
    return render_template(
        "post_list.html",
        posts=pagination.items,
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
