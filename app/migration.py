"""Plan first, then apply the exact same checks inside one transaction."""

import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

import click
from flask import current_app
from flask.cli import with_appcontext

from app import db
from app.catalog import SECTIONS, public, indexes
from app.models import Article, Book, Series

BOOK_LINKS = {
    "聪明的投资者": ["the-intelligent-investor-md1", "the-intelligent-investor-md2"],
    "强风吹拂": ["run-with-the-wind"],
    "阿特拉斯耸耸肩": ["atlas-shrugged"],
    "深度工作": ["deep-works-reading-note"],
}


def snapshot():
    cats, tags, series = indexes()
    paths = [
        "/",
        "/about",
        "/books",
        "/deep-work",
        "/magpie-murders",
        "/blog/",
        "/search-data.json",
        "/sitemap.xml",
        "/robots.txt",
    ]
    for kind, items in [("category", cats), ("tag", tags), ("series", series)]:
        paths.extend(f"/blog/{kind}/{x.slug}" for x in items)
    # The old list grouped recommended series and preserved standalone articles.
    recommended = [s.id for s in series if s.is_recommended]
    size = public().filter(
        Article.series_id.is_(None) | Article.series_id.not_in(recommended)
    ).count() + len(recommended)
    paths.extend("/blog/?page=" + str(page) for page in range(2, (size + 9) // 10 + 1))
    rows = []
    for a in public().order_by(Article.id):
        paths.append("/blog/" + a.slug)
        checksum = hashlib.sha256(
            json.dumps([a.content, a.summary, a.title]).encode()
        ).hexdigest()
        rows.append(
            dict(
                id=a.id,
                slug=a.slug,
                created=str(a.created_at),
                updated=str(a.updated_at),
                public=a.is_published,
                digest=checksum,
                series=a.series_id,
                category=a.category_id,
                tags=sorted(t.id for t in a.tags),
            )
        )
    return dict(
        articles=rows,
        paths=paths,
        books=[
            (
                b.id,
                b.title,
                b.is_reading,
                b.cover,
                b.url,
                b.note_article_id,
                b.note_series_id,
            )
            for b in Book.query.order_by(Book.id)
        ],
        series=[(s.id, s.slug, s.title) for s in series],
    )


def migrate(apply=False):
    data = json.loads(Path(__file__).with_name("classification.json").read_text())
    mapping, errors, changes = {}, [], []
    for section, groups in data.items():
        for topic, slugs in groups.items():
            for slug in slugs:
                if slug in mapping or section not in SECTIONS:
                    errors.append("重复或无效分组 " + slug)
                mapping[slug] = (section, topic)
    before = snapshot()
    query = public().with_for_update() if apply else public()
    articles = {a.slug: a for a in query}
    if len(articles) != len(before["articles"]):
        errors.append("重复路径或快照已变化")
    for slug in sorted(mapping.keys() - articles.keys()):
        errors.append("原路径未匹配 " + slug)
    books = Book.query.all()
    by_name = defaultdict(list)
    links = defaultdict(set)
    all_series = {s.id for s in Series.query}
    for b in books:
        by_name[b.title].append(b)
        if b.note_series_id and b.note_series_id not in all_series:
            errors.append(f"书籍 {b.id} 系列缺失")
        if b.note_article_id and not db.session.get(Article, b.note_article_id):
            errors.append(f"书籍 {b.id} 文章缺失")
        for a in articles.values():
            if a.id == b.note_article_id or (
                a.series_id and a.series_id == b.note_series_id
            ):
                links[a.id].add(b)
    for name, slugs in BOOK_LINKS.items():
        if len(by_name[name]) != 1:
            errors.append("书目待确认 " + name)
            continue
        for slug in slugs:
            if slug in articles:
                links[articles[slug].id].add(by_name[name][0])
    counts = Counter()
    for a in articles.values():
        if a.slug not in mapping and not a.section:
            errors.append("未归类 " + a.slug)
            continue
        section, topic = mapping.get(a.slug, (a.section, a.topic))
        if a.section and a.section != section or section not in SECTIONS:
            errors.append("板块冲突 " + a.slug)
            continue
        counts[section] += 1
        values = {}
        if not a.section:
            values["section"] = section
        if topic and not a.topic:
            values["topic"] = topic
        if a.slug in BOOK_LINKS["聪明的投资者"]:
            order = BOOK_LINKS["聪明的投资者"].index(a.slug) + 1
            if (
                not a.series
                or a.series.slug != "the-intelligent-investor"
                or a.series_order not in (None, order)
            ):
                errors.append("系列或章节冲突 " + a.slug)
            elif a.series_order is None:
                values["series_order"] = order
        additions = sorted(links[a.id] - set(a.books), key=lambda b: b.id)
        if values or additions:
            changes.append(
                dict(
                    id=a.id, slug=a.slug, values=values, books=[b.id for b in additions]
                )
            )
            if apply:
                if values:
                    db.session.execute(
                        db.update(Article)
                        .where(Article.id == a.id)
                        .values(**values, updated_at=Article.updated_at)
                    )
                a.books.extend(additions)
    if apply and not errors:
        db.session.flush()
        db.session.expire_all()
        groups = [{a.id for a in public(key)} for key in SECTIONS]
        ids = {row["id"] for row in before["articles"]}
        if (
            snapshot() != before
            or set.union(*groups) != ids
            or sum(map(len, groups)) != len(ids)
        ):
            errors.append("迁移前后内容、路径或板块集合不一致")
    if apply and not errors:
        db.session.commit()
    else:
        db.session.rollback()
    return dict(counts=dict(counts), errors=errors, changes=changes)


@click.command("classify")
@click.option("--apply", is_flag=True)
@with_appcontext
def classify(apply):
    root = Path(current_app.instance_path)
    root.mkdir(exist_ok=True, mode=0o700)
    before = snapshot()
    before["metadata"] = [
        dict(
            id=a.id,
            section=a.section,
            topic=a.topic,
            series_order=a.series_order,
            books=sorted(b.id for b in a.books),
        )
        for a in public().order_by(Article.id)
    ]
    payload = json.dumps(before, ensure_ascii=False, indent=2)
    dest = root / (
        "catalog-" + hashlib.sha256(payload.encode()).hexdigest()[:16] + ".json"
    )
    if not dest.exists():
        dest.write_text(payload)
    report = migrate(apply)
    click.echo(json.dumps(report, ensure_ascii=False, indent=2))
    if report["errors"]:
        raise click.ClickException("存在待确认项，未写入。")
