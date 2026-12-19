"""Authenticated Markdown workspace. No draft state is read by public routes."""

import hashlib
import re
from pathlib import Path
from uuid import UUID

from flask import Blueprint, abort, jsonify, request, render_template, Response
from flask_login import current_user
from flask_wtf.csrf import generate_csrf
from sqlalchemy.exc import IntegrityError
from slugify import slugify

from app import db
from app.catalog import SECTIONS
from app.models import (
    Article,
    ArticleActivity,
    Book,
    Category,
    Draft,
    Revision,
    Series,
    Tag,
)
from app.models.writing import utc_now
from app.utils.markdown import article_heading, render_markdown, split_header
from app.views.uploads import upload

writing = Blueprint("writing", __name__, url_prefix="/admin/write")
LIMIT = 2 * 1024 * 1024
WORKING = "最新草稿"
LENGTHS = {
    "title": 256,
    "slug": 256,
    "summary": 512,
    "section": 16,
    "topic": 64,
    "tags": 2048,
}
DEFAULT = dict.fromkeys(LENGTHS, "") | dict(
    books=[], category=None, series=None, order=None
)


@writing.before_request
def protect():
    if not current_user.is_authenticated:
        return jsonify(error="登录已过期，请重新登录"), 401
    if not current_user.is_admin:
        abort(403)
    owner = request.headers.get("X-Editor-Owner")
    if owner and owner != str(current_user.id):
        return jsonify(error="登录账户已变化，请返回原账户"), 403


@writing.get("/session")
def session_status():
    return jsonify(owner=current_user.id, token=generate_csrf())


def own(key):
    return Draft.query.filter_by(id=key, owner_id=current_user.id).first_or_404()


def revision(draft, version=None):
    return db.get_or_404(
        Revision, (draft.id, draft.version if version is None else version)
    )


def revision_props(rev):
    # Ignore retired fields in old drafts without rewriting their history.
    return {
        key: value
        for key, value in rev.properties.items()
        if key in DEFAULT or key == "import_heading"
    }


def document(draft, rev=None):
    rev = rev or revision(draft)
    return dict(
        id=draft.id,
        version=rev.version,
        working=rev.action == WORKING,
        source=rev.source,
        props=revision_props(rev),
        time=rev.created.isoformat() + "Z",
        published=draft.published_version,
        article=draft.article_id,
        url="/blog/" + draft.article.slug
        if draft.article and draft.article.is_published
        else None,
    )


def props_from(a):
    return dict(
        title=a.title,
        slug=a.slug,
        summary=a.summary or "",
        section=a.section or "",
        topic=a.topic or "",
        tags=", ".join(t.name for t in a.tags),
        category=a.category_id,
        series=a.series_id,
        order=a.series_order,
        books=sorted(b.id for b in a.books),
    )


def editor(draft=None, article=None):
    initial = (
        document(draft)
        if draft
        else dict(
            version=0,
            source=article.content if article else "",
            props=props_from(article) if article else DEFAULT,
            article=article.id if article else None,
            published=None,
            url="/blog/" + article.slug if article and article.is_published else None,
        )
    )
    return render_template(
        "admin/article_form.html",
        initial=initial,
        categories=Category.query.all(),
        series=Series.query.all(),
        books=Book.query.all(),
        tags=Tag.query.all(),
    )


@writing.get("/<key>")
def edit(key):
    return editor(own(key))


@writing.get("/<key>/state")
def state(key):
    return jsonify(document(own(key)))


@writing.get("/<key>/history")
def history(key):
    d = own(key)
    items = (
        db.session.query(Revision.version, Revision.action, Revision.created)
        .filter_by(draft_id=d.id)
        .order_by(Revision.version.desc())
    )
    # Old clients recorded every save as 保存. They cannot be reliably classified.
    if request.args.get("legacy") != "1":
        items = items.filter(
            (Revision.action != "保存") | (Revision.version == d.version)
        )
    return jsonify(
        [dict(version=v, action=a, time=t.isoformat() + "Z") for v, a, t in items]
    )


@writing.get("/<key>/history/<int:v>")
def previous(key, v):
    d = own(key)
    return jsonify(document(d, revision(d, v)))


@writing.get("/<key>/export")
def export(key):
    d = own(key)
    if request.args.get("public") == "1":
        if not d.article or not d.article.is_published:
            abort(404)
        source = d.article.content
        rev = revision(d, d.published_version) if d.published_version else None
    else:
        rev = revision(d)
        source = rev.source
    # Restore the exact imported bytes only while the file is unchanged.
    removed = (
        rev.properties.get("import_heading") if rev and rev.source == source else None
    )
    if removed:
        at, line, _ = removed
        source = source[:at] + line + source[at:]
    filename = slugify(d.title)[:100] or "draft"
    response = Response(source.encode(), content_type="text/markdown; charset=utf-8")
    response.headers["Content-Disposition"] = f'attachment; filename="{filename}.md"'
    response.headers["X-Draft-Version"] = str(d.version)
    return response


def import_digest(source, title):
    return hashlib.sha256((title + "\0" + source).encode()).hexdigest()


def move_heading(source, props, header, body, *, from_file=False):
    heading = article_heading(body)
    title = header.get("title")
    if not props["title"].strip() and isinstance(title, str) and title.strip():
        props["title"] = title.strip()[: LENGTHS["title"]]
    if not heading:
        return source
    text, start, end = heading
    if not props["title"].strip():
        props["title"] = text[: LENGTHS["title"]]
    # Never remove a different title or truncate the original Markdown.
    if props["title"].strip() != text:
        return source
    base = len(source) - len(body)
    start += base
    end += base
    result = source[:start] + source[end:]
    if from_file:
        # Restore the exact heading on export until the body or title changes.
        props["import_heading"] = [
            start,
            source[start:end],
            import_digest(result, text),
        ]
    return result


def validate(payload):
    if not isinstance(payload, dict):
        abort(400)
    source = payload.get("source")
    fields = payload.get("props")
    if (
        not isinstance(source, str)
        or len(source.encode()) > LIMIT
        or "\x00" in source
        or not isinstance(fields, dict)
    ):
        abort(400, "Markdown 格式错误或超过 2 MB")
    p = DEFAULT | {k: v for k, v in fields.items() if k in DEFAULT}
    for k, n in LENGTHS.items():
        if not isinstance(p[k], str) or len(p[k]) > n:
            abort(400, f"{k} 格式错误或超过 {n} 字符")
    if not isinstance(p["books"], list) or len(p["books"]) > 500:
        abort(400)
    for val in [p["category"], p["series"], p["order"], *p["books"]]:
        if val is not None and (type(val) is not int or not 0 <= val < 2**31):
            abort(400)
    if None in p["books"]:
        abort(400)
    removed = fields.get("import_heading")
    if removed is not None:
        if not (
            isinstance(removed, list)
            and len(removed) == 3
            and type(removed[0]) is int
            and isinstance(removed[1], str)
            and isinstance(removed[2], str)
        ):
            abort(400)
        at, line, digest = removed
        if digest == import_digest(source, p["title"]):
            if not (
                0 <= at <= len(source)
                and len(source.encode()) + len(line.encode()) <= LIMIT
                and re.fullmatch(
                    r" {0,3}#[ \t][^\r\n]+(?:(?:\r\n?|\n)(?:[ \t]*(?:\r\n?|\n))?)?",
                    line,
                )
            ):
                abort(400)
            p["import_heading"] = removed
    if payload.get("extract_title", not p["title"].strip()):
        source = move_heading(source, p, *split_header(source))
    return source, p


@writing.post("/inspect")
def inspect_file():
    f = request.files.get("file")
    if not f or not f.filename.lower().endswith(".md"):
        abort(400, "请选择一个 .md 文件")
    data = f.read(LIMIT + 1)
    try:
        source = data.decode("utf-8")
    except UnicodeError:
        abort(400, "请使用 UTF-8 编码")
    validate(dict(source=source, props={}, extract_title=False))
    header, body = split_header(source)
    props = {"title": request.form.get("title", "").strip()}
    source = move_heading(source, props, header, body, from_file=True)
    if not props["title"]:
        props["title"] = Path(f.filename).stem[: LENGTHS["title"]]
    if isinstance(header.get("section"), str) and header["section"] in SECTIONS:
        props["section"] = header["section"]
    if isinstance(header.get("summary"), str):
        props["summary"] = header["summary"]
    return jsonify(source=source, props=props)


@writing.post("/preview")
def preview():
    data = request.get_json()
    source, p = validate(data)
    result = dict(title=p["title"])
    if source != data["source"]:
        result["source"] = source
    if not data.get("title_only"):
        result["html"], result["toc"] = render_markdown(source, p["title"])
    return jsonify(result)


writing.add_url_rule("/upload", view_func=upload, methods=["POST"])


@writing.errorhandler(400)
def bad_request(error):
    return jsonify(error=error.description), 400


def conflict(key):
    db.session.rollback()
    return jsonify(error="草稿已有新版本", remote=document(own(key))), 409


def save_action(data, *, new=False):
    if data.get("imported"):
        return "导入" if new else "文件更新"
    return "手动保存" if data.get("manual") is True else WORKING


def store_revision(d, source, p, action, previous=None):
    d.title = p["title"]
    # The version is a concurrency token. Only the working row can move to
    # the new token. Manual saves and all other checkpoints are immutable.
    if previous is not None and previous.action == WORKING:
        row = previous
        row.created = utc_now()
    else:
        row = Revision(draft_id=d.id)
        db.session.add(row)
    row.version = d.version
    row.source = source
    row.properties = p
    row.action = action


@writing.post("/")
def create():
    data = request.get_json()
    if not isinstance(data, dict):
        abort(400)
    try:
        key = str(UUID(str(data.get("id"))))
    except ValueError:
        abort(400)
    previous = db.session.get(Draft, key)
    if previous:
        return jsonify(document(own(key)))
    source, p = validate(data)
    article_id = data.get("article")
    if article_id is not None and (type(article_id) is not int or article_id < 1):
        abort(400)
    if article_id:
        article = db.get_or_404(Article, article_id)
        existing = Draft.query.filter_by(article_id=article.id).first()
        if existing:
            return conflict(existing.id)
    d = Draft(
        id=key,
        owner_id=current_user.id,
        version=1,
        article_id=article_id,
        title=p["title"],
    )
    try:
        db.session.add(d)
        db.session.flush()
        if article_id:
            original = props_from(article)
            store_revision(d, article.content, original, "原稿")
            d.published_version = 1 if article.is_published else None
            if article.is_published:
                p["slug"] = article.slug
            if source == article.content and p == original:
                db.session.commit()
                return jsonify(document(d)), 201
            db.session.flush()
            d.version = 2
        store_revision(d, source, p, save_action(data, new=True))
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        if db.session.get(Draft, key):
            return jsonify(document(own(key)))
        existing = Draft.query.filter_by(article_id=article_id).first_or_404()
        return conflict(existing.id)
    return jsonify(document(d)), 201


def resolve(model, pk):
    if pk is None:
        return None
    item = db.session.get(model, pk)
    if not item:
        abort(400, "关联项已删除，请重新选择")
    return item


def publish(d, rev):
    p = rev.properties
    title = p["title"].strip()
    if not title or not rev.source.strip() or p["section"] not in SECTIONS:
        abort(400, "发布需要标题、正文和主板块")
    a = d.article
    if not a or not a.is_published:
        slug = p["slug"].strip() or slugify(title)
        if not re.fullmatch(r"[\w-]{1,256}", slug):
            abort(400, "网址请使用字母、数字、下划线或连字符")
        if Article.query.filter(
            Article.slug == slug, Article.id != d.article_id
        ).first():
            abort(400, "网址已被占用")
        if not a:
            a = Article()
            db.session.add(a)
            d.article = a
        a.slug = slug
        a.created_at = db.func.now()
    if db.engine.dialect.name == "mysql" and len(rev.source.encode()) > 65535:
        abort(400, "正文超过当前 MySQL TEXT 上限，草稿已保留。请先扩展正文列。")
    a.title = title
    a.content = rev.source
    a.summary = p["summary"]
    a.section = p["section"]
    a.topic = p["topic"].strip() or None
    a.is_published = True
    with db.session.no_autoflush:
        a.category = resolve(Category, p["category"])
        a.series = resolve(Series, p["series"])
        a.series_order = p["order"] if a.series else None
        a.books = [resolve(Book, k) for k in dict.fromkeys(p["books"])]
    tags = []
    for name in dict.fromkeys(
        t.strip() for t in re.split("[,，]", p["tags"]) if t.strip()
    ):
        if len(name) > 64 or not slugify(name) or len(slugify(name)) > 64:
            abort(400, "标签无效或过长")
        tag = Tag.query.filter_by(name=name).first()
        if not tag:
            tag = Tag(name=name, slug=slugify(name))
            db.session.add(tag)
        if tag not in tags:
            tags.append(tag)
    a.tags = tags
    db.session.flush()
    ArticleActivity.record_edit(a.id)
    d.published_version = d.version


@writing.post("/<key>/<any(save,restore,publish):action>")
def change(key, action):
    data = request.get_json()
    if not isinstance(data, dict):
        abort(400)
    version = data.get("version")
    if type(version) is not int:
        abort(400, "缺少版本号")
    own(key)
    # The conditional update serializes even simultaneous publish and autosave requests.
    rows = db.session.execute(
        db.update(Draft)
        .where(
            Draft.id == key, Draft.owner_id == current_user.id, Draft.version == version
        )
        .values(version=version + 1, modified=utc_now())
        .execution_options(synchronize_session=False)
    )
    if rows.rowcount != 1:
        return conflict(key)
    db.session.expire_all()
    d = own(key)
    try:
        previous = revision(d, version)
        if action == "save":
            source, p = validate(data)
            if d.article and d.article.is_published:
                p["slug"] = d.article.slug
            kind = save_action(data)
            unchanged = source == previous.source and p == revision_props(previous)
            pin = previous.action == WORKING and kind != WORKING
            if unchanged and not pin:
                # Undo the optimistic increment as well as the modified time.
                result = document(d, previous)
                db.session.rollback()
                return jsonify(result)
            store_revision(d, source, p, kind, previous)
        else:
            target = version if action == "publish" else data.get("target")
            if type(target) is not int:
                abort(400)
            old = revision(d, target)
            p = revision_props(old)
            if action == "publish":
                publish(d, old)
                p["slug"] = d.article.slug
            elif d.article and d.article.is_published:
                p["slug"] = d.article.slug
            store_revision(
                d, old.source, p, "发布" if action == "publish" else "恢复", previous
            )
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        abort(400, "网址或标签重复，未发布")
    return jsonify(document(d))
