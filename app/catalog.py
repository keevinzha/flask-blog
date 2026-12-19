"""Shared public queries. Book notes are never a second publication channel."""

from sqlalchemy import and_
from sqlalchemy.orm import selectinload, joinedload, defer
from app.models import Article, Book, Category, Series, Tag

SECTIONS = {
    "tech": ("技术", "数学、机器学习与医学影像"),
    "invest": ("投资", "投资阅读、行业研究与复盘"),
    "reading": ("阅读", "正在读的书与读后随笔"),
}
TOOLS = [
    dict(
        name="深度工作记录表",
        path="/deep-work",
        order=1,
        description="按周、月、年查看深度工作时间，回顾每次重大突破。",
        related="deep-works-reading-note",
    ),
]
# Explicit editorial choices by stable article ID take priority over shared tags.
RELATED = {}


def public(section=None):
    q = Article.query.filter_by(is_published=True)
    return q.filter_by(section=section) if section else q


def feed(section=None):
    return (
        public(section)
        .options(
            defer(Article.content),
            joinedload(Article.category),
            selectinload(Article.tags),
            joinedload(Article.series),
        )
        .order_by(Article.created_at.desc(), Article.id.desc())
    )


def chapters(query):
    return query.order_by(None).order_by(
        Article.series_order.is_(None),
        Article.series_order,
        Article.created_at,
        Article.id,
    )


def indexes(section=None):
    criteria = [Article.is_published.is_(True)]
    if section:
        criteria.append(Article.section == section)
    return [
        model.query.filter(model.articles.any(and_(*criteria))).order_by(model.id).all()
        for model in (Category, Tag, Series)
    ]


def shelf(status="reading"):
    q = Book.query
    if status != "all":
        q = q.filter_by(is_reading=status == "reading")
    return q.order_by(
        Book.id if status == "reading" else Book.created_at.desc(), Book.id
    )


def notes(book):
    return chapters(public().filter(Article.books.any(Book.id == book.id))).all()


def related_articles(post, candidates):
    explicit = RELATED.get(post.id, [])

    def weight(other):
        if other.id in explicit:
            return (2, -explicit.index(other.id))
        return (
            1,
            int(bool(post.category_id and post.category_id == other.category_id))
            + len(set(other.tags).intersection(post.tags)),
        )

    return sorted(
        (a for a in candidates if a.id != post.id and weight(a) > (1, 0)),
        key=weight,
        reverse=True,
    )[:3]
