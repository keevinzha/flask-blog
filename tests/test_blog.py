"""All writing and destructive tests run in a fresh SQLite database."""

import io
import re
import uuid
from pathlib import Path

import pytest
from PIL import Image

from app import create_app, db
from app.models import Article, Book, Category, Draft, Revision, User
from app.views.writing import DEFAULT
from app.utils.markdown import render_markdown
from config import ProductionConfig


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(
        ProductionConfig,
        "SQLALCHEMY_DATABASE_URI",
        "sqlite:///" + str(tmp_path / "test.db"),
    )
    monkeypatch.setattr(ProductionConfig, "CACHE_TYPE", "SimpleCache")
    monkeypatch.setattr(ProductionConfig, "SECRET_KEY", "isolated-test")
    app = create_app("production")
    app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
    with app.app_context():
        db.create_all()
        db.session.add_all(
            [
                User(
                    id=n,
                    username=str(n),
                    email=f"{n}@example.invalid",
                    password_hash="unused",
                    is_admin=True,
                )
                for n in (1, 2)
            ]
        )
        db.session.add(Book(title="无封面", is_reading=True))
        db.session.commit()
    return app


def browser(app, n=1):
    c = app.test_client()
    with c.session_transaction() as s:
        s["_user_id"] = str(n)
        s["_fresh"] = True
    return c


BASE = "/admin/write/"
SAMPLE = Path(__file__).with_name("roundtrip.md").read_bytes().replace(b"\n", b"\r\n")


IMPORTED_BODY = SAMPLE.replace("# 信息熵与 KL 散度\r\n\r\n".encode(), b"", 1)


def create(c):
    file = c.post(BASE + "inspect", data={"file": (io.BytesIO(SAMPLE), "测试.md")})
    assert file.status_code == 200
    assert file.json["props"]["title"] == "信息熵与 KL 散度"
    data = {
        "source": file.json["source"],
        "imported": True,
        "id": str(uuid.uuid4()),
        "props": DEFAULT
        | file.json["props"]
        | dict(books=[1], section="tech", slug="Keep-"),
    }
    first = c.post(BASE, json=data)
    assert first.status_code == 201
    assert c.post(BASE, json=data).json == first.json
    return BASE + data["id"], first.json


def test_decision_tool(app):
    guest = app.test_client()
    path = "/playground/universal-decision-maker"
    assert f'href="{path}"' in guest.get("/playground").text
    assert path in guest.get("/sitemap.xml").text
    page = guest.get(path)
    assert page.status_code == 200
    assert 'id="decision"' in page.text
    for asset in ("css/decision.css", "js/decision.js", "js/toss.js"):
        assert guest.get("/static/" + asset).status_code == 200


def test_cat_album_and_downloads(app):
    from xml.etree import ElementTree

    from bs4 import BeautifulSoup

    from app.catalog import CAT_MARKS, DEFAULT_CAT

    guest = app.test_client()
    url = "/playground/cats"
    assert f'href="{url}"' in guest.get("/playground").text
    assert url in guest.get("/sitemap.xml").text
    for path in ("/", "/admin/login", "/playground", url):
        page = BeautifulSoup(guest.get(path).data, "html.parser", from_encoding="utf-8")
        assert page.select_one(".brand .cat-mark")["data-cat"] == DEFAULT_CAT
    assert len(page.select(".portrait")) == len(CAT_MARKS)
    assert len(page.select(".wearing")) == 1
    assert page.select_one(f".{DEFAULT_CAT} .wearing")
    for key, (name, _, launched) in CAT_MARKS.items():
        card = page.select_one(f".portrait.{key}")
        assert name in card.h2.text
        assert card.time.text == f"上线于 {launched}"
        assert card.time["datetime"] == launched.replace(" ", "T") + "+08:00"
        if key == "favicon":
            assert card.time["datetime"] == "2022-03-28T23:29+08:00"
        file = guest.get(card.select_one("a[download]")["href"])
        assert file.status_code == 200
        if key == "favicon":
            assert file.data == Path("app/static/favicon.ico").read_bytes()
            continue
        assert file.mimetype == "image/svg+xml"
        assert "attachment" in file.headers["Content-Disposition"]
        svg = ElementTree.fromstring(file.data)
        assert svg.attrib["data-cat"] == key
        assert svg.tag == "{http://www.w3.org/2000/svg}svg"
        assert (svg.find(".//{*}circle") is not None) == (key == "christmas")
    assert guest.get(url + "/unknown.svg").status_code == 404


def test_cat_picker_permissions_persistence_and_copy_isolation(app):
    from bs4 import BeautifulSoup
    from app.catalog import DEFAULT_INTROS

    guest, admin = app.test_client(), browser(app)
    url = "/admin/cats"
    data = {"cat": "classic", "version": 0}
    assert guest.get(url).status_code == 302
    assert guest.post(url, data=data).status_code == 302
    with app.app_context():
        db.session.get(User, 2).is_admin = False
        db.session.commit()
    assert browser(app, 2).post(url, data=data).status_code == 403
    assert admin.post(url, data={"version": 0}).status_code == 400
    assert admin.post(url, data=data | {"cat": "../other"}).status_code == 400
    assert admin.post(url, data=data).status_code == 302
    assert admin.post(url, data=data | {"cat": "favicon"}).status_code == 409
    assert 'data-cat="classic"' in guest.get("/").text

    copy = DEFAULT_INTROS | {"home": "这里是猫窝", "version": 0}
    assert admin.post("/admin/", data=copy).status_code == 302
    assert 'data-cat="classic"' in guest.get("/").text
    assert admin.post(url, data={"cat": "favicon", "version": 1}).status_code == 302
    for path in ("/", "/tech", "/playground", "/admin/login", "/playground/cats"):
        page = BeautifulSoup(guest.get(path).text, "html.parser")
        assert page.select_one(".brand img")["data-cat"] == "favicon"
    assert page.select_one(".favicon .wearing")
    assert len(page.select(".wearing")) == 1
    assert "这里是猫窝" in guest.get("/").text
    page = BeautifulSoup(browser(app).get(url).text, "html.parser")
    assert page.select_one("input[name=cat][checked]")["value"] == "favicon"
    app.config["WTF_CSRF_ENABLED"] = True
    assert admin.post(url, data={"cat": "christmas", "version": 2}).status_code == 400


def test_homepage_copy_defaults_persistence_and_conflict(app):
    from app.catalog import DEFAULT_INTROS, INTRO_LIMIT

    admin = browser(app)
    guest = app.test_client()
    data = {
        "home": '欢迎到猫窝 <script>alert("猫")</script>',
        "tech": "算法与实践",
        "invest": "投资小记",
        "reading": "我的书架与书摘",
        "version": 0,
    }
    assert all(value in guest.get("/").text for value in DEFAULT_INTROS.values())
    assert guest.post("/admin/", data=data).status_code == 302
    with app.app_context():
        db.session.get(User, 2).is_admin = False
        db.session.commit()
    assert browser(app, 2).post("/admin/", data=data).status_code == 403
    assert admin.post("/admin/", data={"version": 0}).status_code == 400
    long = data | {"tech": "长" * (INTRO_LIMIT + 1)}
    assert admin.post("/admin/", data=long).status_code == 400
    result = admin.post("/admin/", data=data)
    assert result.status_code == 302 and result.location.endswith("#homepage-copy")
    assert "首页和板块页已更新" in admin.get("/admin/").text
    home = guest.get("/").text
    assert "&lt;script&gt;" in home and data["home"] not in home
    for key in ("tech", "invest", "reading"):
        assert data[key] in home and data[key] in guest.get("/" + key).text
        assert data[key] in browser(app).get("/admin/").text
    assert admin.post("/admin/", data=data | {"tech": "旧稿"}).status_code == 409
    assert data["tech"] in guest.get("/tech").text
    assert (
        admin.post("/admin/", data=data | {"tech": "  ", "version": 1}).status_code
        == 302
    )
    assert DEFAULT_INTROS["tech"] in guest.get("/tech").text
    assert data["reading"] in guest.get("/").text
    app.config.update(WTF_CSRF_ENABLED=True)
    assert admin.post("/admin/", data=data | {"version": 2}).status_code == 400


def test_https_editor_referrer_and_csrf(app):
    client = browser(app)
    url, doc = create(client)
    app.config.update(WTF_CSRF_ENABLED=True, SESSION_COOKIE_SECURE=True)
    origin = "https://localhost"
    for path in ("/admin/articles/new", url):
        page = client.get(path, base_url=origin)
        assert page.status_code == 200
        assert page.headers["Referrer-Policy"] == "same-origin"
        assert page.cache_control.private and page.cache_control.no_store
        assert page.headers["X-Robots-Tag"] == "noindex"

    token = re.search(r'name="csrf-token" content="([^"]+)"', page.text)[1]
    doc["source"] += "续写"

    def save(headers):
        return client.post(url + "/save", base_url=origin, json=doc, headers=headers)

    csrf = {"X-CSRFToken": token}
    referrer = {"Referer": origin + url}
    assert save(csrf).status_code == 400
    assert save(csrf | {"Referer": "https://other.invalid/"}).status_code == 400
    assert save(referrer).status_code == 400
    saved = save(csrf | referrer)
    assert saved.status_code == 200
    assert saved.json["source"] == doc["source"]
    assert saved.json["version"] == doc["version"] + 1


def test_article_inventory_and_publication(app):
    owner, other = browser(app), browser(app, 2)
    url, doc = create(owner)
    listing = "/admin/articles"
    drafts = listing + "?status=draft"
    published = listing + "?status=published"
    with app.app_context():
        db.session.add(Category(id=1, name="笔记", slug="notes"))
        db.session.commit()
    doc["props"].update(category=1, tags="数学")
    doc = owner.post(url + "/save", json=doc).json
    page = owner.get(drafts).text
    assert "共 1 篇" in page and url in page and "数学" in page
    assert "继续写作" not in owner.get("/admin/").text
    assert "共 0 篇" in owner.get(published).text
    assert "共 0 篇" in other.get(listing).text
    assert "共 1 篇" in owner.get(drafts + "&cat=笔记&q=Keep-").text
    assert "共 0 篇" in owner.get(drafts + "&cat=不存在").text
    doc = owner.post(url + "/publish", json=doc).json
    assert "共 0 篇" in owner.get(drafts).text
    assert "有未发布修改" not in owner.get(published).text
    doc["props"]["title"] = "暂时保密"
    doc = owner.post(url + "/save", json=doc).json
    page = owner.get(listing + "?q=暂时保密").text
    assert "共 1 篇" in page and "有未发布修改" in page
    assert "共 1 篇" in owner.get(listing).text
    assert "共 0 篇" in owner.get(drafts).text
    assert "共 0 篇" in other.get(listing + "?q=暂时保密").text
    public_row = other.get(published).text
    assert (
        "共 1 篇" in public_row
        and url not in public_row
        and "暂时保密" not in public_row
    )
    deletion = f"{listing}/drafts/{doc['id']}/delete"
    assert owner.post(deletion, data={"version": doc["version"]}).status_code == 409
    assert owner.get("/blog/Keep-").status_code == 200
    remove_public = f"{listing}/{doc['article']}/delete"
    assert (
        owner.post(remove_public, data={"version": doc["version"] - 1}).status_code
        == 409
    )
    assert (
        owner.post(remove_public, data={"version": doc["version"]}).status_code == 302
    )
    assert "共 1 篇" in owner.get(drafts).text
    assert "共 0 篇" in owner.get(published).text
    assert owner.get(url + "/state").json["source"] == doc["source"]


def test_inventory_legacy_paging_and_deletion(app):
    owner, other = browser(app), browser(app, 2)
    with app.app_context():
        db.session.add_all(
            Article(
                title=f"旧稿{n}", slug=f"old-{n}", content="正文", is_published=False
            )
            for n in range(20)
        )
        db.session.commit()
        pk = Article.query.first().id
    url, doc = create(owner)
    drafts = "/admin/articles?status=draft"
    first = owner.get(drafts).text
    assert "共 21 篇" in first and "下一页" in first
    assert "上一页" in owner.get(drafts + "&page=2").text
    doc["source"] = "无标题正文"
    doc["props"]["title"] = ""
    saved = owner.post(url + "/save", json=doc).json
    assert "无标题草稿" in owner.get(drafts).text
    deletion = f"/admin/articles/drafts/{doc['id']}/delete"
    assert other.post(deletion, data={"version": saved["version"]}).status_code == 404
    assert owner.post(deletion, data={"version": doc["version"]}).status_code == 409
    assert owner.post(deletion, data={"version": saved["version"]}).status_code == 302
    assert owner.get(url).status_code == 404
    key = str(uuid.uuid4())
    revised = owner.post(BASE, json=doc | {"id": key, "article": pk}).json
    assert "共 20 篇" in owner.get(drafts).text
    assert "共 19 篇" in other.get(drafts).text
    result = owner.post(
        f"/admin/articles/drafts/{key}/delete", data={"version": revised["version"]}
    )
    assert result.status_code == 302
    with app.app_context():
        assert Article.query.count() == 19 and not Revision.query.count()


def test_roundtrip_and_versions(app):
    a, b, c = browser(app), browser(app), browser(app)
    url, doc = create(a)
    assert a.get(url + "/export").data == SAMPLE
    assert b.get(url + "/state").json == doc
    doc["source"] += "\r\n手机续写  \r\n"
    saved = b.post(url + "/save", json=doc)
    assert saved.status_code == 200
    assert c.get(url + "/state").json == saved.json
    assert c.get(url + "/export").data == doc["source"].encode()
    doc["source"] = "过期文件"
    conflict = a.post(url + "/save", json=doc)
    assert conflict.status_code == 409 and conflict.json["remote"] == saved.json
    assert c.post(url + "/publish", json={"version": 1}).status_code == 409
    assert c.get(url + "/export").data != doc["source"].encode()
    with app.app_context():
        assert (
            Draft.query.count() == 1
            and Revision.query.count() == 2
            and Article.query.count() == 0
        )


def test_publication_and_restoration(app):
    admin = browser(app)
    guest = app.test_client()
    url, doc = create(admin)
    assert guest.get("/blog/Keep-").status_code == 404
    assert b"Keep-" not in guest.get("/sitemap.xml").data
    published = admin.post(
        url + "/publish", json={"version": 1, "source": "wrong"}
    ).json
    assert published["url"] == "/blog/Keep-"
    assert "信息熵与 KL 散度" in guest.get("/books/1").text
    published["props"].update(
        section="reading", slug="private-slug", title="秘密草稿", tags="秘密标签"
    )
    published["source"] = "秘密内容"
    next_doc = admin.post(url + "/save", json=published).json
    assert admin.get(url + "/export?public=1").data == SAMPLE
    for path in [
        "/",
        "/tech",
        "/reading",
        "/invest",
        "/about",
        "/blog/Keep-",
        "/archive",
        "/search-data.json",
        "/books/1",
        "/blog/",
        "/sitemap.xml",
    ]:
        r = guest.get(path)
        assert r.status_code == 200
        assert "秘密" not in r.text and "private-slug" not in r.text
    assert guest.get("/blog/private-slug").status_code == 404
    pub = admin.post(url + "/publish", json=next_doc)
    assert pub.json["url"] == "/blog/Keep-"
    assert "秘密内容" in guest.get("/blog/Keep-").text
    assert (
        "秘密草稿" in guest.get("/reading").text
        and "秘密草稿" not in guest.get("/tech").text
    )
    restored = admin.post(
        url + "/restore", json={"version": pub.json["version"], "target": 1}
    )
    assert restored.json["source"].encode() == IMPORTED_BODY
    assert admin.get(url + "/export").data == SAMPLE
    assert "秘密内容" in guest.get("/blog/Keep-").text
    with app.app_context():
        assert Article.query.count() == 1
        book = db.session.get(Book, 1)
        book.is_reading = False
        db.session.commit()
    assert "无封面" not in guest.get("/").text
    assert "无封面" in guest.get("/books").text
    assert "秘密草稿" in guest.get("/books/1").text


def test_protection(app, monkeypatch):
    c = browser(app)
    url, doc = create(c)
    guest = app.test_client()
    for client in (browser(app, 2), guest):
        for suffix in ("", "/export", "/history", "/state", "/history/1"):
            assert client.get(url + suffix).status_code in (401, 404)
        for path in ("/save", "/publish", "/restore"):
            assert client.post(url + path, json=doc).status_code in (401, 404)
    for path in ("preview", "upload", "inspect", ""):
        assert guest.post(BASE + path, json=doc).status_code == 401
    fake = c.post(BASE + "upload", data={"image": (io.BytesIO(b"<html>"), "bad.png")})
    assert fake.status_code == 400
    calls = []

    def put(data, suffix):
        calls.append(suffix)
        if len(calls) == 1:
            raise OSError()
        return "https://example.invalid/test.png"

    monkeypatch.setattr("app.views.uploads.put_image", put)
    for code in (503, 200):
        buf = io.BytesIO()
        Image.new("RGB", (5, 5)).save(buf, "PNG")
        buf.seek(0)
        assert (
            c.post(BASE + "upload", data={"image": (buf, "x.png")}).status_code == code
        )
    assert calls == ["png", "png"]
    doc.update(
        source='<script>danger()</script>\n\n<img src="javascript:bad" onerror="bad()"><a href="javascript:bad">bad</a>'
    )
    text = c.post(BASE + "preview", json=doc).json["html"]
    for unsafe in ("<script", "javascript:", "onerror"):
        assert unsafe not in text


def test_preview(app):
    c = browser(app)
    url, doc = create(c)
    content = c.post(BASE + "preview", json=doc).json["html"]
    assert content == render_markdown(doc["source"], doc["props"]["title"])[0]
    for marker in (
        "arithmatex",
        "footnote",
        "<table",
        "checkbox",
        "curve%20A.png?v=2&amp;size=large",
        "$10",
        "highlight",
    ):
        assert marker in content
    assert "custom_note" not in content and "信息熵与 KL 散度" not in content
    edge = "价格 $10 和 $20  \n下一行\n\n![图][id]\n\n[id]: https://example.org/a%20B?A=1&b=2#c\n\n$$\n\\begin{matrix}1&2\\\\3&4\\end{matrix}\n$$\n\n$\\notARealCommand$"
    body = render_markdown(edge)[0]
    assert (
        "价格 $10 和 $20" in body and "<br>" in body and "a%20B?A=1&amp;b=2#c" in body
    )
    assert "matrix" in body and "notARealCommand" in body
    assert c.get(url + "/export").data == SAMPLE


def test_empty_and_validation(app):
    c = browser(app)
    for path in (
        "/",
        "/invest",
        "/reading",
        "/tech",
        "/archive",
        "/books",
        "/playground",
        "/deep-work",
    ):
        assert c.get(path).status_code == 200
    assert "清除筛选" in c.get("/tech?topic=unknown").text
    assert "还没有写过" in c.get("/books/1").text
    url, doc = create(c)
    doc["props"]["section"] = ""
    saved = c.post(url + "/save", json=doc).json
    assert c.post(url + "/publish", json=saved).status_code == 400
    assert c.get(url + "/state").json == saved
    assert app.test_client().get("/blog/Keep-").status_code == 404


def test_edit_existing_article_keeps_path_and_old_snapshot(app):
    with app.app_context():
        article = Article(
            title="初版",
            slug="Keep-Case-",
            content="旧正文",
            section="tech",
            is_published=True,
        )
        db.session.add(article)
        db.session.commit()
        pk = article.id
        stamp = article.created_at
    admin = browser(app)
    assert admin.get("/admin/articles/%s/edit" % pk).status_code == 200
    draft = dict(
        id=str(uuid.uuid4()),
        article=pk,
        source="新正文",
        props=DEFAULT
        | dict(title="新版", section="reading", slug="changed", books=[1]),
    )
    result = admin.post(BASE, json=draft)
    assert result.status_code == 201 and result.json["props"]["slug"] == "Keep-Case-"
    url = BASE + draft["id"]
    assert admin.get(url + "/history/1").json["source"] == "旧正文"
    assert admin.get(url + "/export?public=1").data.decode() == "旧正文"
    assert browser(app, 2).get("/admin/articles/%s/edit" % pk).status_code == 403
    assert admin.post(BASE, json=draft | dict(id=str(uuid.uuid4()))).status_code == 409
    assert admin.post(url + "/publish", json=result.json).status_code == 200
    with app.app_context():
        a = db.session.get(Article, pk)
        assert (a.created_at, a.content, a.slug, a.section) == (
            stamp,
            "新正文",
            "Keep-Case-",
            "reading",
        )
        assert Article.query.count() == 1 and Draft.query.count() == 1
    assert admin.get("/blog/Keep-Case-").status_code == 200
    assert admin.get("/blog/changed").status_code == 404


def test_reopen_storage(app):
    c = browser(app)
    url, doc = create(c)
    # A second application and connection pool read only the durable copy.
    new = create_app("production")
    new.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
    assert browser(new).get(url + "/state").json == doc
    assert (
        c.post(url + "/save", json=doc, headers={"X-Editor-Owner": "2"}).status_code
        == 403
    )


def test_rendering_edges():
    value = render_markdown(
        "价格 $100，$200，$p_i=q_i$。\n\n> 证明\n> $$\n> f(x)=x\n> $$\n> 结束"
    )[0]
    assert "价格 $100，$200" in value and value.count("arithmatex") == 2
    assert "$$" not in value


def test_inline_math_closing_dollar_after_soft_break():
    formula = r"p\sum_{k=2}^{\infty}k(k-1)(1-p)^{k-1}"
    source = f"把$k=1$代入${formula}\n$可以发现这一项等于0。"
    html = render_markdown(source)[0]
    assert html.count('class="arithmatex"') == 2
    assert rf"\({formula}\)</span>可以发现" in html
    assert "$" not in html
    # A blank line, a currency amount or code must not create a formula.
    literal = "价格 $100\n$200\n\n$x\n\n$另一个段落\n\n`$k$`"
    assert "arithmatex" not in render_markdown(literal)[0]


def test_cos_process_environment(app, monkeypatch):
    from unittest.mock import patch
    from app.views.uploads import put_image

    assert "COS_SECRET_ID" not in app.config and "COS_SECRET_KEY" not in app.config
    app.config.update(
        COS_BUCKET="sample-123",
        COS_REGION="ap-nanjing",
        COS_DOMAIN="https://img.keevinzha.com/",
        COS_PREFIX="images/",
    )
    monkeypatch.delenv("COS_SECRET_ID", raising=False)
    monkeypatch.delenv("COS_SECRET_KEY", raising=False)
    with (
        app.app_context(),
        patch("qcloud_cos.CosConfig") as config,
        patch("qcloud_cos.CosS3Client") as client,
    ):
        with pytest.raises(RuntimeError, match="COS 未配置"):
            put_image(b"stub", "png")
        client.assert_not_called()
        monkeypatch.setenv("COS_SECRET_ID", "fixture-id")
        monkeypatch.setenv("COS_SECRET_KEY", "fixture-value")
        url = put_image(b"stub", "png")
        config.assert_called_once_with(
            Region="ap-nanjing",
            SecretId="fixture-id",
            SecretKey="fixture-value",
            Scheme="https",
        )
        upload = client.return_value.put_object
        key = upload.call_args.kwargs["Key"]
        assert re.fullmatch(r"images/[0-9a-f]{40}\.png", key)
        assert url == "https://img.keevinzha.com/" + key
        upload.assert_called_once_with(
            Bucket="sample-123", Key=key, Body=b"stub", ContentType="image/png"
        )
        app.config["COS_PREFIX"] = "../"
        with pytest.raises(RuntimeError, match="COS 目录无效"):
            put_image(b"stub", "png")
        assert upload.call_count == 1


def test_head_does_not_record_reader(app):
    with app.app_context():
        db.session.add(
            Article(
                title="Check",
                content="正文",
                slug="probe",
                section="tech",
                is_published=True,
                view_count=10,
            )
        )
        db.session.commit()
    client = app.test_client()
    assert client.head("/blog/probe").status_code == 200
    with app.app_context():
        assert Article.query.one().view_count == 10
    assert client.get("/blog/probe").status_code == 200
    with app.app_context():
        assert Article.query.one().view_count == 11


def test_book_status_and_finished_year(app):
    from app.catalog import reading_year

    current = reading_year()
    admin = browser(app)
    url = "/admin/books/1/status"
    assert app.test_client().post(url, data={"is_reading": "0"}).status_code == 302
    assert admin.post(url, data={"is_reading": "bad"}).status_code == 400
    assert admin.post("/admin/books/new", data={"title": "新书"}).status_code == 302
    with app.app_context():
        assert all(b.is_reading and b.finished_year is None for b in Book.query)

    assert admin.post(url, data={"is_reading": "0"}).status_code == 302
    with app.app_context():
        book = db.session.get(Book, 1)
        assert not book.is_reading and book.finished_year == current
    edit = "/admin/books/1/edit"
    form = {"title": "无封面", "is_reading": "0"}
    for bad in ("20x5", "99", str(current + 1)):
        assert admin.post(edit, data=form | {"finished_year": bad}).status_code == 400
    assert admin.post(edit, data=form | {"finished_year": current - 1}).status_code == 302
    assert admin.post(edit, data=form | {"author": "作者"}).status_code == 302
    assert admin.post(url, data={"is_reading": "0"}).status_code == 302
    with app.app_context():
        book = db.session.get(Book, 1)
        assert book.finished_year == current - 1 and book.author == "作者"
    assert admin.post(url, data={"is_reading": ["1", "0"]}).status_code == 302
    with app.app_context():
        book = db.session.get(Book, 1)
        assert book.is_reading and book.finished_year is None


def test_shelf_groups_and_filters(app):
    from bs4 import BeautifulSoup
    from app.catalog import reading_year

    current = reading_year()
    prev = current - 1
    admin = browser(app)
    for title, year in (("今年读完", ""), ("往年读完", prev), ("更早读完", prev - 1)):
        data = dict(title=title, is_reading="0", finished_year=year)
        assert admin.post("/admin/books/new", data=data).status_code == 302
    guest = app.test_client()

    def page(path):
        response = guest.get(path)
        assert response.status_code == 200
        return BeautifulSoup(response.text, "html.parser")

    shelf = page("/books")
    assert "无封面" not in shelf.text
    assert "今年读完" in shelf.select_one(f"section#year-{current}").text
    assert [d["id"] for d in shelf.select("details.shelf-group")] == [
        f"year-{prev}", f"year-{prev - 1}"
    ]
    assert not shelf.select("details.shelf-group[open]")
    assert len(page("/books?status=all").select(".cover-link")) == 4
    assert len(page("/books?status=reading").select(".cover-link")) == 1
    past = shelf.select_one(f"#year-{prev} .cover-link")
    detail = page(past["href"])
    assert f"{prev} 年读完" in detail.text
    back = detail.find("a", string="← 返回书架")["href"]
    assert page(back).select_one(f"details#year-{prev}[open]")
    filtered = page(f"/books?status=all&year={prev}")
    assert len(filtered.select(".cover-link")) == 1
    assert filtered.select_one(f"section#year-{prev}")
    book = page(filtered.select_one(".cover-link")["href"])
    assert f"year={prev}" in book.find("a", string="← 返回书架")["href"]


@pytest.mark.parametrize(
    "markdown,title,body",
    [
        ("# 读书笔记\n\n## 第一章\n# 另一个", "读书笔记", "## 第一章\n# 另一个"),
        ("\ufeff# C#\r\n\r\n正文", "C#", "\ufeff正文"),
        ("## 章节\n    # 代码\n#标签\n> # 引用", "", None),
        ("#   \n普通段落\n## 小节", "", None),
        (
            "~~~py\n# 注释\n~~~\n# **正文** ###\n内容",
            "正文",
            "~~~py\n# 注释\n~~~\n内容",
        ),
        ("```\n# 假标题\n```\n# 真标题\n内容", "真标题", "```\n# 假标题\n```\n内容"),
        ("---\ntitle: 指定标题\n---\n# 另一个标题\n正文", "指定标题", None),
        (
            "---\nsummary: 摘要\n---\n# 我的标题\n正文",
            "我的标题",
            "---\nsummary: 摘要\n---\n正文",
        ),
    ],
)
def test_markdown_heading(app, markdown, title, body):
    c = browser(app)
    expected = markdown if body is None else body
    data = {"source": markdown, "props": {"section": "tech"}, "id": str(uuid.uuid4())}
    preview = c.post(BASE + "preview", json=data).json
    assert preview["title"] == title and preview.get("source", markdown) == expected
    saved = c.post(BASE, json=data).json
    assert saved["props"]["title"] == title and saved["source"] == expected
    original = markdown.encode()
    imported = c.post(
        BASE + "inspect", data={"file": (io.BytesIO(original), "文件名.md")}
    ).json
    assert imported["props"]["title"] == (title or "文件名")
    assert imported["source"] == expected
    result = c.post(BASE, json=imported | {"id": str(uuid.uuid4())}).json
    assert c.get(BASE + result["id"] + "/export").data == original


def test_manual_title_preserved_on_import_and_publish(app):
    c = browser(app)
    source = "# 正文一级标题\n\n## 二级标题\n正文"
    imported = c.post(
        BASE + "inspect",
        data={
            "file": (io.BytesIO(source.encode()), "文章.md"),
            "title": "手动填写",
        },
    ).json
    assert imported["props"]["title"] == "手动填写" and imported["source"] == source
    saved = c.post(
        BASE,
        json={
            "source": source,
            "props": {"section": "reading"},
            "id": str(uuid.uuid4()),
        },
    ).json
    published = c.post(BASE + saved["id"] + "/publish", json=saved)
    assert published.status_code == 200
    with app.app_context():
        article = Article.query.one()
        assert article.title == "正文一级标题"
        assert article.content == "## 二级标题\n正文"


def test_working_copy_and_manual_checkpoints(app):
    c = browser(app)
    doc = c.post(
        BASE,
        json={
            "id": str(uuid.uuid4()),
            "source": "第一段",
            "props": {"title": "历史测试", "section": "tech"},
        },
    ).json
    url = BASE + doc["id"]
    stale = doc

    def history():
        return [item["action"] for item in c.get(url + "/history").json]

    for n in range(20):
        doc["props"]["tags"] = f"标签{n}"
        doc = c.post(url + "/save", json=doc).json
        assert doc["working"] and history() == ["最新草稿"]
    with app.app_context():
        assert Revision.query.count() == 1
    assert c.get(url + "/state").json["props"]["tags"] == "标签19"
    assert c.post(url + "/save", json=doc).json == doc
    for path in ("/save", "/publish", "/restore"):
        assert c.post(url + path, json=stale).status_code == 409
    pinned = c.post(url + "/save", json=doc | {"manual": True}).json
    assert not pinned["working"] and history() == ["手动保存"]
    assert c.post(url + "/save", json=pinned | {"manual": True}).json == pinned
    doc = c.post(url + "/save", json=pinned | {"source": "草稿修改"}).json
    doc = c.post(url + "/save", json=doc | {"source": "编辑中"}).json
    assert history() == ["最新草稿", "手动保存"]
    assert c.get(url + "/history/" + str(pinned["version"])).json["source"] == "第一段"
    doc = c.post(url + "/save", json=doc | {"manual": True, "source": "第二段"}).json
    assert history() == ["手动保存", "手动保存"]
    doc = c.post(url + "/save", json=doc | {"source": "第三段"}).json
    doc = c.post(url + "/publish", json=doc).json
    assert doc["published"] == doc["version"] and history() == [
        "发布",
        "手动保存",
        "手动保存",
    ]
    assert c.post(url + "/save", json=doc).json == doc
    doc = c.post(url + "/save", json=doc | {"source": "未发布"}).json
    doc = c.post(url + "/restore", json=doc | {"target": pinned["version"]}).json
    assert history() == ["恢复", "发布", "手动保存", "手动保存"]
    assert doc["source"] == "第一段"
    assert c.get(url + "/export?public=1").data.decode() == "第三段"


def test_import_and_legacy_saves(app):
    c = browser(app)
    url, doc = create(c)
    doc = c.post(url + "/save", json=doc | {"source": "新稿"}).json
    doc = c.post(
        url + "/save", json=doc | {"imported": True, "source": "重新导入"}
    ).json
    assert [r["action"] for r in c.get(url + "/history").json] == ["文件更新", "导入"]
    with app.app_context():
        db.session.get(Revision, (doc["id"], 1)).action = "保存"
        db.session.commit()
    doc = c.post(url + "/save", json=doc | {"source": "又改了一次"}).json
    assert [r["action"] for r in c.get(url + "/history").json] == [
        "最新草稿",
        "文件更新",
    ]
    assert len(c.get(url + "/history?legacy=1").json) == 3
    assert c.get(url + "/history/1").json["source"].encode() == IMPORTED_BODY
    assert (
        c.post(url + "/restore", json=doc | {"target": 1}).json["source"].encode()
        == IMPORTED_BODY
    )


def test_retired_article_settings_and_old_revisions(app):
    client = browser(app)
    retired = {"recommended": True, "theme": "intelligent_investor"}
    url, doc = create(client)
    with app.app_context():
        original = db.session.get(Revision, (doc["id"], 1))
        original.properties = original.properties | retired
        db.session.commit()

    for path in ("/admin/articles/new", url):
        html = client.get(path).text
        assert 'name="recommended"' not in html and 'name="theme"' not in html
        assert 'name="series"' in html and 'name="order"' in html
        assert "theme-toggle" in html
    for path in ("/state", "/history/1"):
        assert client.get(url + path).json == doc
    doc["props"].update(retired)
    saved = client.post(url + "/save", json=doc).json
    assert saved["version"] == 1 and retired.keys().isdisjoint(saved["props"])
    saved = client.post(url + "/save", json=doc | {"source": "更新"}).json
    restored = client.post(url + "/restore", json=saved | {"target": 1}).json
    assert retired.keys().isdisjoint(restored["props"])
    assert client.get(url + "/export").data == SAMPLE
    published = client.post(url + "/publish", json=restored).json
    assert retired.keys().isdisjoint(published["props"])
    with app.app_context():
        article = db.session.get(Article, published["article"])
        assert not article.is_recommended and article.theme is None
        assert db.session.get(Revision, (doc["id"], 1)).properties["recommended"]
        article.is_recommended, article.theme = True, "legacy"
        db.session.commit()
    assert "badge-featured" not in client.get("/admin/articles").text
    assert client.post(url + "/publish", json=published).status_code == 200
    with app.app_context():
        article = db.session.get(Article, published["article"])
        assert article.is_recommended and article.theme == "legacy"


def test_retired_series_settings_and_public_list(app):
    from app.models import Series
    from bs4 import BeautifulSoup

    c = browser(app)
    form = dict(title="专题甲", slug="sample", theme="legacy", is_recommended="1")
    assert c.post("/admin/series/new", data=form).status_code == 302
    with app.app_context():
        series = Series.query.one()
        assert not series.is_recommended and series.theme is None
        series.theme, series.is_recommended = "old", True
        for n in range(12):
            db.session.add(
                Article(
                    title=f"第{n}章",
                    slug=f"chapter-{n}",
                    content="正文",
                    series_id=series.id,
                    series_order=n,
                    section="invest",
                    is_published=n != 0,
                )
            )
        db.session.commit()
        edit = f"/admin/series/{series.id}/edit"
    for path in ("/admin/series/new", edit):
        html = c.get(path).text
        assert 'name="theme"' not in html and 'name="is_recommended"' not in html
        assert "推荐到主页" not in html and "页面主题" not in html
        assert 'name="description"' in html and "theme-toggle" in html
    assert c.post(edit, data=form | {"description": "专题简介"}).status_code == 302
    with app.app_context():
        series = Series.query.one()
        assert series.description == "专题简介"
        assert series.theme == "old" and series.is_recommended

    def links(path):
        page = app.test_client().get(path)
        assert page.status_code == 200
        soup = BeautifulSoup(page.text, "html.parser")
        return [a["href"] for a in soup.select(".book-post h2 a")]

    chapters = [f"/blog/chapter-{n}" for n in range(1, 12)]
    assert links("/blog/") + links("/blog/?page=2") == chapters[::-1]
    assert links("/blog/series/sample") == chapters[:10]
    assert c.get("/blog/?page=3").status_code == 404


def test_book_autofill(app, monkeypatch):
    from importlib import import_module
    from urllib.parse import parse_qs, urlsplit
    import json

    admin = import_module("app.views.admin")
    monkeypatch.delenv("GOOGLE_BOOKS_API_KEY", raising=False)
    calls = []
    book = {
        "title": "三体",
        "author": "刘慈欣",
        "cover": "https://cdn.weread.qq.com/weread/cover/12/123/s_123.jpg",
        "readerLink": "https://weread.qq.com/web/reader/test",
        "intro": "不需要发送给浏览器",
    }

    def lookup(req, timeout):
        url = urlsplit(req.full_url)
        assert url.hostname == "weread.qq.com" and timeout < 5
        calls.append(parse_qs(url.query)["keyword"][0])
        rows = [
            {"bookInfo": book},
            None,
            {"bookInfo": {}},
            {
                "bookInfo": {
                    "title": "另一版",
                    "cover": "javascript:bad",
                    "readerLink": "javascript:bad",
                }
            },
        ]
        return io.BytesIO(json.dumps({"books": rows}).encode())

    monkeypatch.setattr(admin, "urlopen", lookup)
    path = "/admin/books/search"
    assert app.test_client().get(path + "?q=abc").status_code == 302
    c = browser(app)
    assert c.get(path + "?q=+").status_code == 400
    assert not calls
    response = c.get(path, query_string={"q": " 三体 & 地球 "})
    assert response.status_code == 200 and calls == ["三体 & 地球"]
    assert response.json["items"] == [
        {
            "volumeInfo": {
                "title": "三体",
                "authors": ["刘慈欣"],
                "imageLinks": {
                    "thumbnail": book["cover"],
                    "large": "https://cdn.weread.qq.com/weread/cover/12/123/t9_123.jpg",
                },
                "infoLink": book["readerLink"],
            }
        },
        {"volumeInfo": {"title": "另一版"}},
    ]
    with app.app_context():
        assert Book.query.count() == 1


def test_book_autofill_failure_and_deadline(app, monkeypatch):
    from importlib import import_module
    from threading import Event

    admin = import_module("app.views.admin")
    c = browser(app)
    url = "/admin/books/search?q=test"
    for payload, status in [
        (b'{"books":[]}', 200),
        (b'{"error":"busy"}', 502),
        (b"<html>", 502),
    ]:
        monkeypatch.setattr(admin, "urlopen", lambda *a, **kw: io.BytesIO(payload))
        response = c.get(url)
        assert response.status_code == status and response.json["items"] == []

    done = Event()

    def slow_request(*args, **kwargs):
        done.wait(2)
        return io.BytesIO(b'{"books":[]}')

    monkeypatch.setattr(admin, "urlopen", slow_request)
    monkeypatch.setattr(admin, "_BOOK_TIMEOUT", 0.05)
    try:
        response = c.get(url)
        assert response.status_code == 504 and "超时" in response.json["error"]
    finally:
        done.set()


@pytest.mark.parametrize(
    "base",
    [
        "https://cdn.weread.qq.com/weread/cover/16/yuewen_909893/",
        "https://wfqqreader-1252317822.image.myqcloud.com/cover/363/33820363/",
    ],
)
def test_high_resolution_book_covers(app, base):
    from bs4 import BeautifulSoup
    from app.models.about import cover_urls

    small = base + "s_909893.jpg"
    large = base + "t9_909893.jpg"
    assert cover_urls(small) == cover_urls(large) == (large, small)
    for custom in (
        None,
        small + "?signature=test",
        "https://cdn.weread.qq.com/outpic/42/book.jpg",
        "https://example.org/cover/363/33820363/s_909893.jpg",
    ):
        assert cover_urls(custom) == (custom, None)
    with app.app_context():
        db.session.get(Book, 1).cover = small
        db.session.commit()
    c = app.test_client()
    for path in ("/", "/about", "/reading", "/books?status=all", "/books/1"):
        page = c.get(path)
        img = BeautifulSoup(page.text, "html.parser").select_one(
            ".covers img, .volume img"
        )
        assert img["src"] == large and img["data-cover-fallback"] == small
    with app.app_context():
        assert db.session.get(Book, 1).cover == small
