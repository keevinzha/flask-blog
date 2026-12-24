"""Shared public queries. Book notes are never a second publication channel."""

from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import and_
from sqlalchemy.orm import selectinload, joinedload, defer
from app.models import Article, Book, Category, Series, Tag
from app.models.homepage import HomepageCopy
from app import db

SECTIONS = {
    "tech": ("技术", "数学、机器学习与医学影像"),
    "invest": ("投资", "投资阅读、行业研究与复盘"),
    "reading": ("阅读", "正在读的书与读后随笔"),
}
DEFAULT_INTROS = {
    "home": "一个关于技术、投资与阅读的个人博客。",
    **{key: description for key, (_, description) in SECTIONS.items()},
}
INTRO_LIMIT = 160


def introductions():
    settings = db.session.get(HomepageCopy, HomepageCopy.INTRODUCTIONS)
    return DEFAULT_INTROS | (settings.overrides if settings else {})


DEFAULT_CAT = "christmas"
# Launch times are in Beijing time. The favicon marks the first published post.
CAT_MARKS = {
    "christmas": ("圣诞猫", "一只耳朵藏进帽子，另一只留着听雪。", "2026-12-19 14:01"),
    "classic": ("眯眼猫", "两弯笑眼、四根胡须，猫窝的第一版页眉头像。", "2026-12-19 13:23"),
    "favicon": ("小黑猫", "从浏览器标签页里探出头来的小黑猫。", "2022-03-28 23:29"),
}


def header_cat():
    settings = db.session.get(HomepageCopy, HomepageCopy.HEADER_CAT)
    key = settings.overrides.get("cat") if settings else None
    return key if isinstance(key, str) and key in CAT_MARKS else DEFAULT_CAT


TOOLS = [
    dict(
        name="决策器",
        path="/playground/universal-decision-maker",
        order=-1,
        description="两个选项抛硬币，三个起掷骰子。让猫窝帮你选一个。",
    ),
    dict(
        name="小猫头像册",
        path="/playground/cats",
        order=0,
        description="看看猫窝用过的小猫头。",
    ),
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


def reading_year():
    return datetime.now(ZoneInfo("Asia/Shanghai")).year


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
