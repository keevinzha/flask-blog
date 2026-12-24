from collections import Counter, defaultdict
from flask import Response, abort, render_template, request, url_for

from app import db
from app.catalog import (
    CAT_MARKS,
    SECTIONS,
    TOOLS,
    feed,
    introductions,
    public,
    reading_year,
    shelf,
    notes,
)
from app.models import Book, Project
from app.views.main import main


@main.get("/")
def index():
    latest = {k: feed(k).first() for k in SECTIONS}
    return render_template(
        "home.html",
        intros=introductions(),
        latest=latest,
        recent=feed().limit(6).all(),
        books=shelf().limit(4).all(),
        projects=Project.query.filter_by(is_active=True)
        .order_by(Project.id)
        .limit(3)
        .all(),
    )


@main.get("/tech", defaults={"section": "tech"})
@main.get("/invest", defaults={"section": "invest"})
@main.get("/reading", defaults={"section": "reading"})
def section_page(section):
    rows = feed(section).all()
    groups = Counter(a.topic for a in rows if a.topic)
    priority = ["数学基础", "机器学习", "医学影像", "论文阅读", "编程开发", "折腾记录"]
    groups = dict(
        sorted(
            groups.items(),
            key=lambda item: (
                priority.index(item[0]) if item[0] in priority else len(priority)
            ),
        )
    )
    cats = Counter(a.category for a in rows if a.category)
    tags = Counter(t for a in rows for t in a.tags)
    series = defaultdict(list)
    for a in rows:
        if a.series:
            series[a.series].append(a)
    topic, category, tag = (request.args.get(k) for k in ("topic", "category", "tag"))
    filtered = [
        a
        for a in rows
        if (not topic or a.topic == topic)
        and (not category or a.category and a.category.slug == category)
        and (not tag or any(t.slug == tag for t in a.tags))
    ]
    return render_template(
        "section.html",
        description=introductions()[section],
        active=section,
        posts=filtered,
        groups=groups,
        cats=cats,
        tags=tags,
        series=series,
        filtered=bool(topic or category or tag),
        books=shelf().all() if section == "reading" else [],
    )


@main.get("/archive")
def archive():
    section = request.args.get("section")
    months = defaultdict(list)
    for a in feed(section):
        months[a.created_at.strftime("%Y 年 %m 月")].append(a)
    return render_template("archive.html", active="archive", months=months)


@main.get("/books")
def read_books():
    status = request.args.get("status", "read")
    books = shelf(status).all() if status in ("read", "reading", "all") else []
    groups = defaultdict(list)
    for book in books:
        key = "reading" if book.is_reading else book.finished_year
        groups[key].append(book)
    years = sorted((key for key in groups if isinstance(key, int)), reverse=True)
    selected = request.args.get("year", type=int)
    keys = [selected] if selected else ["reading", *years, None]
    return render_template(
        "read_books.html",
        active="reading",
        groups={key: groups[key] for key in keys if key in groups},
        status=status,
        years=years,
        selected=selected,
        current_year=reading_year(),
        expanded=request.args.get("expand", type=int),
    )


@main.get("/books/<int:book_id>")
def book(book_id):
    b = db.get_or_404(Book, book_id)
    selected = request.args.get("year", type=int)
    back = url_for(
        "main.read_books",
        status=request.args.get("status", "all"),
        year=selected,
        expand=b.finished_year if not selected else None,
        _anchor=f"year-{b.finished_year}" if b.finished_year else None,
    )
    return render_template("book.html", active="reading", book=b, posts=notes(b), back=back)


@main.get("/playground")
def playground():
    return render_template(
        "playground.html",
        active="playground",
        tools=[
            (
                t,
                public().filter_by(slug=t["related"]).first()
                if t.get("related")
                else None,
            )
            for t in sorted(TOOLS, key=lambda item: item["order"])
        ],
    )


@main.get("/playground/universal-decision-maker")
def decision():
    return render_template("decision.html", active="playground")


@main.get("/playground/cats")
def cat_gallery():
    return render_template("cats.html", active="playground", cats=CAT_MARKS)


@main.get("/playground/cats/<variant>.svg")
def cat_svg(variant):
    if variant not in CAT_MARKS or variant == "favicon":
        abort(404)
    return Response(
        render_template("_cat.svg", variant=variant, standalone=True),
        mimetype="image/svg+xml",
        headers={"Content-Disposition": f'attachment; filename="maowo-{variant}.svg"'},
    )
