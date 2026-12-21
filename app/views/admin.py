# -*- coding: utf-8 -*-
"""
@Time ： 2026/5/3 16:05
@Auth ： keevinzha
@File ：admin.py
@IDE ：PyCharm
"""
import json
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from http.client import HTTPException
from datetime import date
from flask import abort, Blueprint, render_template, redirect, url_for, request, flash, jsonify
from flask_login import login_user, logout_user, login_required, current_user
from app import db, cache
from app.catalog import CAT_MARKS, DEFAULT_INTROS, INTRO_LIMIT, reading_year
from app.models.homepage import HomepageCopy
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import defer, selectinload
from sqlalchemy.orm.exc import StaleDataError
from app.models import Draft, Revision, User, Article, Category, Tag, Series
from app.models.article_activity import ArticleActivity
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from app.models.about import Book, Project, cover_urls
from app.models.deep_work import DeepWorkSession, build_weeks_json
from slugify import slugify

admin = Blueprint('admin', __name__)


@admin.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('admin.dashboard'))
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        user = User.query.filter_by(username=username).first()
        if user and user.check_password(password):
            login_user(user)
            return redirect(url_for('admin.dashboard'))
        flash('用户名或密码错误', 'error')
    return render_template('admin/login.html')


@admin.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('main.index'))


def article_inventory():
    # One row per existing article, plus the owner's drafts awaiting first publication.
    # Keep a foreign draft's lock on a public article without loading its contents.
    keys = db.union_all(
        db.select(Article.id.label("article_id"), Draft.id.label("draft_id"))
        .outerjoin(Draft, Draft.article_id == Article.id)
        .where(
            Article.is_published.is_(True)
            | Draft.id.is_(None)
            | (Draft.owner_id == current_user.id)
        ),
        db.select(db.null(), Draft.id).where(
            Draft.article_id.is_(None), Draft.owner_id == current_user.id
        ),
    ).subquery()
    return (
        db.session.query(
            Article, Draft, Revision.properties,
            (keys.c.draft_id.is_not(None) & Draft.id.is_(None)).label("locked"),
        )
        .select_from(keys)
        .outerjoin(Article, Article.id == keys.c.article_id)
        .outerjoin(Draft, (Draft.id == keys.c.draft_id) & (Draft.owner_id == current_user.id))
        .outerjoin(
            Revision,
            (Revision.draft_id == Draft.id) & (Revision.version == Draft.version),
        )
    )


def recent_first(query):
    return query.order_by(
        db.func.coalesce(Draft.modified, Article.created_at).desc(),
        Article.id.desc(), Draft.id.desc(),
    )


def save_introductions(values, version):
    if any(len(text) > INTRO_LIMIT or "\x00" in text for text in values.values()):
        return f"请填写有效的纯文字，每段最多 {INTRO_LIMIT} 个字符。", 400
    conflict = "文案已在别处更新。请先复制你的修改，再刷新页面核对最新内容。", 409
    row = db.session.get(HomepageCopy, HomepageCopy.INTRODUCTIONS)
    if version != (row.version if row else 0):
        return conflict
    if row is None:
        row = HomepageCopy(id=HomepageCopy.INTRODUCTIONS)
        db.session.add(row)
    row.overrides = {
        key: text for key, text in values.items() if text and text != DEFAULT_INTROS[key]
    }
    try:
        db.session.commit()
    except (StaleDataError, IntegrityError):
        db.session.rollback()
        return conflict
    return None, 200


@admin.route('/', methods=['GET', 'POST'])
@login_required
def dashboard():
    if request.method == "POST":
        version = request.form.get("version", type=int)
        if version is None or not DEFAULT_INTROS.keys() <= request.form.keys():
            abort(400)
        values = {key: request.form[key].strip() for key in DEFAULT_INTROS}
        error, status = save_introductions(values, version)
        if not error:
            flash("已保存，首页和板块页已更新。", "homepage")
            return redirect(url_for("admin.dashboard", _anchor="homepage-copy"))
    else:
        row = db.session.get(HomepageCopy, HomepageCopy.INTRODUCTIONS)
        version = row.version if row else 0
        values = DEFAULT_INTROS | (row.overrides if row else {})
        error, status = None, 200
    article_count, published_count = article_inventory().with_entities(
        db.func.count(), db.func.count(db.case((Article.is_published.is_(True), 1)))
    ).one()
    return render_template(
        "admin/dashboard.html",
        cats=CAT_MARKS,
        intros=values,
        intro_defaults=DEFAULT_INTROS,
        intro_limit=INTRO_LIMIT,
        intro_version=version,
        intro_error=error,
        article_count=article_count,
        recent=recent_first(article_inventory().options(defer(Article.content))).limit(6).all(),
        published_count=published_count,
        category_count=Category.query.count(),
        tag_count=Tag.query.count(),
        today_views=ArticleActivity.today_total(),
    ), status


@admin.route("/cats", methods=["GET", "POST"])
@login_required
def dashboard_cats():
    row = db.session.get(HomepageCopy, HomepageCopy.HEADER_CAT)
    if request.method == "POST":
        key = request.form.get("cat")
        version = request.form.get("version", type=int)
        if key not in CAT_MARKS or version is None:
            abort(400)
        if version == (row.version if row else 0):
            if row is None:
                row = HomepageCopy(id=HomepageCopy.HEADER_CAT)
                db.session.add(row)
            row.overrides = {"cat": key}
            try:
                db.session.commit()
            except (IntegrityError, StaleDataError):
                db.session.rollback()
            else:
                flash(f"已将前后台页眉更新为「{CAT_MARKS[key][0]}」。", "success")
                return redirect(url_for("admin.dashboard_cats"))
        flash("页眉猫头已在别处更新，已载入最新选择，请核对后再保存。", "error")
        row = db.session.get(HomepageCopy, HomepageCopy.HEADER_CAT)
    return render_template(
        "admin/cats.html", cats=CAT_MARKS, version=row.version if row else 0
    ), 409 if request.method == "POST" else 200


@admin.route('/articles')
@login_required
def articles():
    search_q = request.args.get("q", "").strip()
    filter_cat = request.args.get("cat", "")
    status = request.args.get("status", "")
    categories = Category.query.order_by(Category.name).all()
    query = article_inventory().options(defer(Article.content), selectinload(Article.tags))
    if status == "draft":
        query = query.filter(Article.is_published.is_not(True))
    elif status == "published":
        query = query.filter(Article.is_published.is_(True))
    if search_q:
        query = query.filter(
            Article.title.contains(search_q) | Article.slug.contains(search_q)
            | Draft.title.contains(search_q)
            | Revision.properties["slug"].as_string().contains(search_q)
        )
    if filter_cat:
        category_id = next((c.id for c in categories if c.name == filter_cat), -1)
        query = query.filter(
            db.case(
                (Draft.id.is_not(None), Revision.properties["category"].as_integer()),
                else_=Article.category_id,
            ) == category_id
        )
    pagination = recent_first(query).paginate(page=request.args.get("page", 1, type=int), per_page=20)
    return render_template(
        "admin/articles.html",
        pagination=pagination,
        categories=categories,
        category_names={c.id: c.name for c in categories},
        search_q=search_q,
        filter_cat=filter_cat,
        status=status,
    )


@admin.before_request
def check_admin():
    if current_user.is_authenticated and not current_user.is_admin and request.endpoint != 'admin.logout':
        abort(403)


@admin.route('/articles/new')
@login_required
def article_new():
    from app.views.writing import editor
    return editor()


@admin.route('/articles/<int:article_id>/edit')
@login_required
def article_edit(article_id):
    from app.views.writing import editor
    draft=Draft.query.filter_by(article_id=article_id).first()
    if draft:
        if draft.owner_id!=current_user.id:
            abort(403)
        return redirect(url_for('writing.edit',key=draft.id))
    return editor(article=db.get_or_404(Article,article_id))


@admin.post("/articles/drafts/<key>/delete")
@login_required
def draft_delete(key):
    draft = Draft.query.filter_by(id=key, owner_id=current_user.id).with_for_update().first_or_404()
    if draft.article_id is not None and draft.article.is_published:
        abort(409)
    if draft.version != request.form.get("version", type=int):
        abort(409)
    # A legacy unpublished article may have acquired a revision history.
    article = draft.article
    Revision.query.filter_by(draft_id=draft.id).delete(synchronize_session=False)
    db.session.delete(draft)
    if article:
        db.session.delete(article)
    db.session.commit()
    flash("草稿已删除", "success")
    return redirect(url_for("admin.articles"))


@admin.post("/articles/<int:article_id>/delete")
@login_required
def article_delete(article_id):
    draft = Draft.query.filter_by(article_id=article_id).with_for_update().first()
    article = db.get_or_404(Article, article_id)
    if draft:
        if draft.owner_id != current_user.id:
            abort(403)
        if not article.is_published or draft.version != request.form.get("version", type=int):
            abort(409)
        draft.article_id = None
        draft.published_version = None
    db.session.delete(article)
    db.session.commit()
    cache.clear()
    flash("已删除公开版本，保留草稿" if draft else "文章已删除", "success")
    return redirect(url_for("admin.articles"))


@admin.route('/categories')
@login_required
def categories():
    categories = Category.query.all()
    return render_template('admin/categories.html', categories=categories)

@admin.route('/categories/new', methods=['GET', 'POST'])
@login_required
def category_new():
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        slug = slugify(request.form.get('slug', '').strip() or name)
        description = request.form.get('description', '').strip()
        if Category.query.filter_by(slug=slug).first():
            flash('该slug已存在，请换一个', 'error')
            return render_template('admin/category_form.html', category=None)
        category = Category(name=name, slug=slug, description=description)
        db.session.add(category)
        db.session.commit()
        cache.clear()
        flash('分类已创建', 'success')
        return redirect(url_for('admin.categories'))
    return render_template('admin/category_form.html', category=None)

@admin.route('/categories/<int:category_id>/edit', methods=['GET', 'POST'])
@login_required
def category_edit(category_id):
    category = Category.query.get_or_404(category_id)
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        slug = slugify(request.form.get('slug', '').strip() or name)
        existing = Category.query.filter_by(slug=slug).first()
        if existing and existing.id != category_id:
            flash('该slug已存在，请换一个', 'error')
            return render_template('admin/category_form.html', category=category)
        category.name = name
        category.slug = slug
        category.description = request.form.get('description', '').strip()
        db.session.commit()
        cache.clear()
        flash('分类已更新', 'success')
        return redirect(url_for('admin.categories'))
    return render_template('admin/category_form.html', category=category)

@admin.route('/categories/<int:category_id>/delete', methods=['POST'])
@login_required
def category_delete(category_id):
    category = Category.query.get_or_404(category_id)
    Article.query.filter_by(category_id=category_id).update({'category_id': None})
    db.session.delete(category)
    db.session.commit()
    cache.clear()
    flash('分类已删除', 'success')
    return redirect(url_for('admin.categories'))

@admin.route('/tags')
@login_required
def tags():
    tags = Tag.query.all()
    return render_template('admin/tags.html', tags=tags)

@admin.route('/tags/new', methods=['GET', 'POST'])
@login_required
def tag_new():
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        slug = slugify(request.form.get('slug', '').strip() or name)
        if Tag.query.filter_by(slug=slug).first():
            flash('该slug已存在，请换一个', 'error')
            return render_template('admin/tag_form.html', tag=None)
        tag = Tag(name=name, slug=slug)
        db.session.add(tag)
        db.session.commit()
        cache.clear()
        flash('标签已创建', 'success')
        return redirect(url_for('admin.tags'))
    return render_template('admin/tag_form.html', tag=None)

@admin.route('/tags/<int:tag_id>/edit', methods=['GET', 'POST'])
@login_required
def tag_edit(tag_id):
    tag = Tag.query.get_or_404(tag_id)
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        slug = slugify(request.form.get('slug', '').strip() or name)
        existing = Tag.query.filter_by(slug=slug).first()
        if existing and existing.id != tag_id:
            flash('该slug已存在，请换一个', 'error')
            return render_template('admin/tag_form.html', tag=tag)
        tag.name = name
        tag.slug = slug
        db.session.commit()
        cache.clear()
        flash('标签已更新', 'success')
        return redirect(url_for('admin.tags'))
    return render_template('admin/tag_form.html', tag=tag)

@admin.route('/tags/<int:tag_id>/delete', methods=['POST'])
@login_required
def tag_delete(tag_id):
    tag = Tag.query.get_or_404(tag_id)
    tag.articles = []  # 清除中间表关联
    db.session.delete(tag)
    db.session.commit()
    cache.clear()
    flash('标签已删除', 'success')
    return redirect(url_for('admin.tags'))


@admin.route('/series')
@login_required
def series_list():
    series = Series.query.all()
    return render_template('admin/series.html', series=series)

@admin.route('/series/new', methods=['GET', 'POST'])
@login_required
def series_new():
    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        slug = slugify(request.form.get('slug', '').strip() or title)
        description = request.form.get('description', '').strip()
        if Series.query.filter_by(slug=slug).first():
            flash('该slug已存在，请换一个', 'error')
            return render_template('admin/series_form.html', series=None)
        s = Series(title=title, slug=slug, description=description)
        db.session.add(s)
        db.session.commit()
        cache.clear()
        flash('专题已创建', 'success')
        return redirect(url_for('admin.series_list'))
    return render_template('admin/series_form.html', series=None)

@admin.route('/series/<int:series_id>/edit', methods=['GET', 'POST'])
@login_required
def series_edit(series_id):
    series = db.get_or_404(Series, series_id)
    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        slug = slugify(request.form.get('slug', '').strip() or title)
        existing = Series.query.filter_by(slug=slug).first()
        if existing and existing.id != series_id:
            flash('该slug已存在，请换一个', 'error')
            return render_template('admin/series_form.html', series=series)
        series.title = title
        series.slug = slug
        series.description = request.form.get('description', '').strip()
        db.session.commit()
        cache.clear()
        flash('专题已更新', 'success')
        return redirect(url_for('admin.series_list'))
    return render_template('admin/series_form.html', series=series)

@admin.route('/series/<int:series_id>/delete', methods=['POST'])
@login_required
def series_delete(series_id):
    series = Series.query.get_or_404(series_id)
    Article.query.filter_by(series_id=series_id).update({'series_id': None})
    db.session.delete(series)
    db.session.commit()
    cache.clear()
    flash('专题已删除', 'success')
    return redirect(url_for('admin.series_list'))

@admin.route('/books')
@login_required
def books():
    books = Book.query.order_by(Book.created_at.desc()).all()
    return render_template('admin/books.html', books=books)


# urlopen's socket timeout applies to each address, not the whole lookup.
# Bound both the worker's wait and the number of background lookups.
_book_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="book-search")
_BOOK_TIMEOUT = 5


def _search_weread(query):
    params = urlencode(dict(keyword=query, maxIdx=0, fragmentSize=30, count=8))
    req = Request(
        "https://weread.qq.com/web/search/global?" + params,
        headers={"User-Agent": "MaoWoBooks/1.0 (https://keevinzha.com)"},
    )
    with urlopen(req, timeout=3) as response:
        data = json.loads(response.read(1024 * 1024))
    if not isinstance(data, dict) or not isinstance(data.get("books"), list):
        raise ValueError("Unexpected book search response")

    items = []
    for row in data["books"][:8]:
        info = row.get("bookInfo") if isinstance(row, dict) else None
        if not isinstance(info, dict):
            continue
        title = info.get("title")
        if not isinstance(title, str) or not title.strip():
            continue
        author = info.get("author")
        cover = info.get("cover")
        link = info.get("readerLink")
        if not isinstance(link, str) or not link.startswith("https://weread.qq.com/"):
            link = info.get("deepLink")
        # Retain the response shape used by open editor tabs.
        volume = {"title": title.strip()[:128]}
        if isinstance(author, str) and author.strip():
            volume["authors"] = [author.strip()[:64]]
        if (
            isinstance(cover, str)
            and cover.startswith("https://")
            and len(cover) <= 256
        ):
            large, small = cover_urls(cover)
            volume["imageLinks"] = {"thumbnail": small or cover}
            if small and len(large) <= 256:
                volume["imageLinks"]["large"] = large
        if (
            isinstance(link, str)
            and link.startswith("https://weread.qq.com/")
            and len(link) <= 256
        ):
            volume["infoLink"] = link
        items.append({"volumeInfo": volume})
    if data["books"] and not items:
        raise ValueError("No usable book records")
    return items


@admin.get("/books/search")
@login_required
def book_search():
    query = request.args.get("q", "").strip()[:160]
    if not query:
        return jsonify(items=[], error="请先输入书名。"), 400
    lookup = _book_pool.submit(_search_weread, query)
    try:
        items = lookup.result(timeout=_BOOK_TIMEOUT)
    except (FutureTimeout, TimeoutError):
        lookup.cancel()
        return jsonify(items=[], error="搜索超时，请重试或手动填写。"), 504
    except (OSError, HTTPException, ValueError):
        return jsonify(
            items=[], error="暂时无法查询微信读书，请稍后重试或手动填写。"
        ), 502
    return jsonify(items=items)


def _set_book_status(book):
    # The checkbox sends "1" before the hidden "0" when checked.
    status = request.form.get('is_reading', '1' if not book.id else '0')
    if status not in ('0', '1'):
        abort(400)
    if status == '1':
        book.is_reading = True
        book.finished_year = None
        return

    current = reading_year()
    year = request.form.get('finished_year', '').strip()
    if year:
        if not (len(year) == 4 and year.isdecimal() and 1000 <= int(year) <= current):
            abort(400, description=f'读完年份应在 1000 到 {current} 年之间。')
        book.finished_year = int(year)
    elif book.is_reading or not book.id:
        book.finished_year = current
    book.is_reading = False


@admin.post('/books/<int:book_id>/status')
@login_required
def book_status(book_id):
    book = db.get_or_404(Book, book_id)
    if 'is_reading' not in request.form:
        abort(400)
    _set_book_status(book)
    db.session.commit()
    return redirect(url_for('admin.books', _anchor=f'book-{book.id}'))


def _book_form(book):
    if request.method == 'POST':
        is_new = book.id is None
        _set_book_status(book)
        book.title = request.form.get('title', '').strip()
        book.author = request.form.get('author', '').strip()
        book.cover = request.form.get('cover', '').strip() or None
        book.url = request.form.get('url', '').strip() or None
        if is_new:
            db.session.add(book)
        db.session.commit()
        flash('书籍已添加' if is_new else '书籍已更新', 'success')
        return redirect(url_for('admin.books'))
    return render_template('admin/book_form.html', book=book, current_year=reading_year())


@admin.route('/books/new', methods=['GET', 'POST'])
@login_required
def book_new():
    return _book_form(Book(is_reading=True))


@admin.route('/books/<int:book_id>/edit', methods=['GET', 'POST'])
@login_required
def book_edit(book_id):
    return _book_form(db.get_or_404(Book, book_id))


@admin.route('/books/<int:book_id>/delete', methods=['POST'])
@login_required
def book_delete(book_id):
    book = Book.query.get_or_404(book_id)
    db.session.delete(book)
    db.session.commit()
    flash('书籍已删除', 'success')
    return redirect(url_for('admin.books'))


@admin.route('/projects')
@login_required
def projects():
    projects = Project.query.order_by(Project.created_at.desc()).all()
    return render_template('admin/projects.html', projects=projects)

@admin.route('/projects/new', methods=['GET', 'POST'])
@login_required
def project_new():
    if request.method == 'POST':
        project = Project(
            title=request.form.get('title', '').strip(),
            description=request.form.get('description', '').strip(),
            url=request.form.get('url', '').strip() or None,
            is_active=bool(request.form.get('is_active')),
        )
        db.session.add(project)
        db.session.commit()
        flash('项目已添加', 'success')
        return redirect(url_for('admin.projects'))
    return render_template('admin/project_form.html', project=None)

@admin.route('/projects/<int:project_id>/edit', methods=['GET', 'POST'])
@login_required
def project_edit(project_id):
    project = Project.query.get_or_404(project_id)
    if request.method == 'POST':
        project.title = request.form.get('title', '').strip()
        project.description = request.form.get('description', '').strip()
        project.url = request.form.get('url', '').strip() or None
        project.is_active = bool(request.form.get('is_active'))
        db.session.commit()
        flash('项目已更新', 'success')
        return redirect(url_for('admin.projects'))
    return render_template('admin/project_form.html', project=project)

@admin.route('/projects/<int:project_id>/delete', methods=['POST'])
@login_required
def project_delete(project_id):
    project = Project.query.get_or_404(project_id)
    db.session.delete(project)
    db.session.commit()
    flash('项目已删除', 'success')
    return redirect(url_for('admin.projects'))


@admin.route('/deep-work')
@login_required
def deep_work():
    today = date.today()
    weeks = build_weeks_json(year=today.year)
    return render_template('admin/deep_work_table_admin.html',
                           weeks_json=json.dumps(weeks))


@admin.route('/deep-work/api', methods=['POST'])
@login_required
def deep_work_api():
    data = request.get_json(force=True)
    action = data.get('action')
    today = date.today()

    if action in ('add', 'add_bt'):
        session = data.get('session', {})
        s = DeepWorkSession(
            session_date=today,
            is_breakthrough=(action == 'add_bt'),
            seed=int(session.get('seed', 0)),
        )
        db.session.add(s)
        db.session.commit()
        return jsonify({'ok': True, 'id': s.id})

    if action in ('remove', 'remove_bt'):
        week_idx = data.get('week_idx')
        tick_idx = data.get('tick_idx')
        if week_idx is None or tick_idx is None:
            return jsonify({'ok': False, 'error': 'missing indices'}), 400

        # Rebuild week list to resolve indices to a DB row
        weeks = build_weeks_json(year=today.year)
        if week_idx >= len(weeks):
            return jsonify({'ok': False, 'error': 'week_idx out of range'}), 400

        week_sessions_in_db = (
            DeepWorkSession.query
            .filter(db.extract("year", DeepWorkSession.session_date) == today.year)
            .order_by(DeepWorkSession.session_date, DeepWorkSession.id)
            .all()
        )

        # Rebuild the same grouping to find the right row
        from collections import defaultdict
        grouped: dict = defaultdict(list)
        for s in week_sessions_in_db:
            iso = s.session_date.isocalendar()
            grouped[(iso[0], iso[1])].append(s)

        sorted_keys = sorted(grouped.keys())
        # Ensure current week key exists (matches build_weeks_json)
        current_iso = today.isocalendar()
        current_key = (current_iso[0], current_iso[1])
        if current_key not in grouped:
            grouped[current_key] = []
            sorted_keys = sorted(grouped.keys())

        if week_idx >= len(sorted_keys):
            return jsonify({'ok': False, 'error': 'week_idx out of range'}), 400

        target_key = sorted_keys[week_idx]
        target_sessions = grouped[target_key]

        if tick_idx >= len(target_sessions):
            return jsonify({'ok': False, 'error': 'tick_idx out of range'}), 400

        target = target_sessions[tick_idx]

        if action == 'remove':
            db.session.delete(target)
        else:  # remove_bt
            target.is_breakthrough = False

        db.session.commit()
        return jsonify({'ok': True})

    return jsonify({'ok': False, 'error': 'unknown action'}), 400
