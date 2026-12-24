"""Run with python -m tests.browser_flow after npm ci. Uses only a temporary database."""

from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import secrets
import logging
import os
import subprocess

from playwright.sync_api import sync_playwright, expect
from werkzeug.serving import make_server

from config import ProductionConfig
from app import create_app, db
from app.models import User, Draft, Article

logging.getLogger("werkzeug").setLevel(logging.ERROR)
out = Path("instance/screens")
out.mkdir(parents=True, exist_ok=True)
with TemporaryDirectory() as temp, sync_playwright() as playwright:
    ProductionConfig.SQLALCHEMY_DATABASE_URI = "sqlite:///" + temp + "/session.db"
    ProductionConfig.CACHE_TYPE = "SimpleCache"
    ProductionConfig.SECRET_KEY = secrets.token_hex()
    app = create_app("production")
    password = secrets.token_hex()
    with app.app_context():
        db.create_all()
        user = User(username="editor", email="test@example.invalid", is_admin=True)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
    # Flask-WTF checks the browser's Referer on HTTPS writes only.
    cert, key = str(Path(temp) / "cert.pem"), str(Path(temp) / "key.pem")
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-subj",
            "/CN=localhost",
            "-days",
            "1",
            "-out",
            cert,
            "-keyout",
            key,
        ],
        check=True,
        capture_output=True,
    )
    server = make_server("127.0.0.1", 0, app, threaded=True, ssl_context=(cert, key))
    Thread(target=server.serve_forever, daemon=True).start()
    origin = "https://127.0.0.1:" + str(server.server_port)
    browser = playwright.chromium.launch(channel=os.getenv("CHROME_CHANNEL", "chrome"))
    errors = []

    def session(width):
        page = browser.new_page(
            ignore_https_errors=True,
            color_scheme="light",
            viewport=dict(width=width, height=850),
            is_mobile=width < 500,
            has_touch=width < 500,
        )
        page.set_default_timeout(6500)
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.route(
            "**/*",
            lambda r: r.continue_() if r.request.url.startswith(origin) else r.abort(),
        )
        page.goto(origin + "/admin/login")
        if width == 1440:
            page.emulate_media(color_scheme="dark")
            expect(page.locator("html")).to_have_attribute("data-theme", "dark")
            page.locator(".theme-toggle").click()
            expect(page.locator("html")).to_have_attribute("data-theme", "light")
        page.fill("#username", "editor")
        page.fill("#password", password)
        page.click("button[type=submit]")
        return page

    def saved(page):
        expect(page.locator("#sync")).to_contain_text("已同步", timeout=8000)

    a = session(1440)
    expect(a.locator("html")).to_have_attribute("data-theme", "light")
    a.locator('a[href="/admin/cats"]').click()
    a.locator("label.classic").click()
    expect(a.locator(".cat-preview .cat-mark")).to_have_attribute("data-cat", "classic")
    expect(a.locator(".masthead .cat-mark")).to_have_attribute("data-cat", "christmas")
    a.screenshot(path=str(out / "cat-picker.png"))
    a.get_by_role("button", name="保存猫头").click()
    expect(a.locator(".masthead .cat-mark")).to_have_attribute("data-cat", "classic")
    a.goto(origin + "/admin/")
    a.locator(".theme-toggle").click()
    a.locator("a[href='#homepage-copy']").click()
    a.fill("#intro-home", "这是我的猫窝")
    a.fill("#intro-tech", "技术手记")
    a.screenshot(path=str(out / "homepage-copy.png"))
    a.get_by_role("button", name="保存首页文案").click()
    expect(a.locator(".copy-saved")).to_be_visible()
    a.goto(origin + "/")
    expect(a.locator(".intro p")).to_have_text("这是我的猫窝")
    expect(a.locator(".gateway.tech p")).to_have_text("技术手记")
    a.goto(origin + "/tech")
    expect(a.locator(".intro p")).to_have_text("技术手记")
    print("homepage copy passed")
    a.goto(origin + "/admin/series/new")
    expect(a.locator("[name=theme],[name=is_recommended]")).to_have_count(0)
    expect(a.locator(".theme-toggle")).to_be_visible()
    a.fill("#title", "写作专题")
    a.fill("#slug", "writing")
    a.fill("#description", "专题说明")
    a.locator("button[type=submit]").click()
    a.locator('a[href$="/edit"]').first.click()
    expect(a.locator("#description")).to_have_value("专题说明")
    expect(a.locator("[name=theme],[name=is_recommended]")).to_have_count(0)
    print("simplified series form passed")
    a.goto(origin + "/admin/articles/new")
    expect(a.locator("html")).to_have_attribute("data-theme", "dark")
    a.locator(".theme-toggle").click()
    expect(a.locator("html")).to_have_attribute("data-theme", "light")
    expect(a.locator("[name=theme],[name=recommended]")).to_have_count(0)
    expect(a.locator("[name=series] option")).to_have_count(2)
    sample = Path("tests/roundtrip.md").read_bytes().replace(b"\n", b"\r\n")
    a.set_input_files(
        "#md", dict(name="信息熵.md", mimeType="text/markdown", buffer=sample)
    )
    expect(a.locator("#title")).to_have_value("信息熵与 KL 散度")
    a.select_option("[name=section]", "tech")
    a.locator("#properties summary").click()
    a.locator("#source").press("Meta+s")
    saved(a)
    url = a.url
    assert "/admin/write/" in url
    expect(a.locator("mjx-container")).to_have_count(2)
    inline_math = a.locator("#preview span.arithmatex")
    expect(inline_math).to_have_css("overflow-x", "visible")
    expect(inline_math.locator("mjx-container")).to_have_css("overflow-x", "visible")
    expect(a.locator("#preview div.arithmatex")).to_have_css("overflow-x", "auto")
    a.locator("#source").evaluate("el=>{el.scrollTop=0;el.setSelectionRange(0,0)}")
    a.locator("#preview").evaluate("el=>el.scrollTop=0")
    a.screenshot(path=str(out / "editor-desktop.png"))
    with a.expect_download() as download:
        a.click("#more")
        a.click("#export")
    assert download.value.path().read_bytes() == sample
    print("desktop roundtrip passed")
    b = session(375)
    b.locator(".menu-button").click()
    expect(b.locator("#navigation")).to_be_visible()
    b.keyboard.press("Escape")
    expect(b.locator("#navigation")).to_be_hidden()
    b.locator(".theme-toggle").click()
    b.locator('a[href="/admin/cats"]').click()
    expect(b.locator("input[value=classic]")).to_be_checked()
    b.locator("label.favicon").click()
    b.screenshot(path=str(out / "cat-picker-mobile.png"), full_page=True)
    assert b.evaluate("document.documentElement.scrollWidth") <= 375
    b.get_by_role("button", name="保存猫头").click()
    b.goto(origin + "/playground/cats")
    expect(b.locator(".favicon .wearing")).to_have_text("当前页眉")
    expect(b.locator(".masthead img")).to_have_attribute("data-cat", "favicon")
    print("cat selection and preview passed")
    b.goto(origin + "/playground/universal-decision-maker")
    b.locator("#option-0").fill("山")
    b.locator("#option-1").fill("海")
    b.locator("#add").click()
    b.locator("#option-2").fill("家")
    expect(b.locator("fieldset .throw")).to_have_text("掷骰子")
    b.locator(".stage").click()
    expect(b.locator("#add")).to_be_disabled()
    b.locator("#skip").click()
    expect(b.locator("dialog")).to_be_visible()
    number = int(b.locator("#face").inner_text().split()[0])
    expect(b.locator("#winner")).to_have_text("山海家"[number - 1])
    b.locator("#edit").click()
    b.locator(".choice button").last.click()
    expect(b.locator("fieldset .throw")).to_have_text("抛硬币")
    b.locator("fieldset .throw").click()
    b.locator("#skip").click()
    face = b.locator("#face").inner_text()
    expect(b.locator("#winner")).to_have_text({"正面": "山", "反面": "海"}[face])
    b.keyboard.press("Escape")
    for n in range(3, 9):
        b.locator("#add").click()
        expect(b.locator("#odds")).to_have_text(f"D{n} · 每项 1/{n}")
    expect(b.locator("#add")).to_be_disabled()
    expect(b.locator(".choice")).to_have_count(8)
    b.locator(".choice button").last.click()
    expect(b.locator("#add")).to_be_enabled()
    print("decision tool passed")
    b.goto(origin + "/admin/")
    expect(b.locator("#intro-tech")).to_have_value("技术手记")
    b.locator("#homepage-copy").screenshot(path=str(out / "homepage-copy-mobile.png"))
    b.get_by_role("link", name="草稿").click()
    expect(b.locator("html")).to_have_attribute("data-theme", "dark")
    expect(b.locator(".inventory tbody tr")).to_have_count(1)
    assert b.evaluate("document.documentElement.scrollWidth") <= 375
    b.screenshot(path=str(out / "articles-mobile.png"), full_page=True)
    b.get_by_role("link", name="信息熵与 KL 散度").click()
    assert b.url == url
    text = (
        sample.decode().replace("\r\n", "\n").replace("# 信息熵与 KL 散度\n\n", "", 1)
    )
    expect(b.locator("#source")).to_have_value(text)
    b.locator("#source").focus()
    b.locator("#source").dispatch_event("compositionstart")
    b.fill("#source", text + "手机续写")
    b.wait_for_timeout(2150)
    assert "已同步" not in b.inner_text("#sync")
    with b.expect_response(url + "/save", timeout=8000) as saving:
        b.locator("#source").dispatch_event("compositionend")
    assert saving.value.ok, saving.value.status
    assert saving.value.request.headers.get("referer") == url
    saved(b)
    b.click("#toggle")
    expect(b.locator("#preview")).to_contain_text("手机续写")
    b.click("#toggle")
    b.screenshot(path=str(out / "editor-mobile.png"))
    assert b.evaluate("document.documentElement.scrollWidth") <= 375
    c = session(1280)
    c.goto(url)
    expect(c.locator("#source")).to_have_value(text + "手机续写")
    print("three sessions passed")
    a.fill("#source", "旧版本续写")
    a.click("#save")
    expect(a.locator("#compare")).to_be_visible()
    a.click("#accept")
    assert a.input_value("#source").endswith("手机续写")
    print("conflict passed")
    b.context.set_offline(True)
    b.fill("#source", "offline version")
    b.wait_for_timeout(2400)
    expect(b.locator("#sync")).to_contain_text("仅本机保存")
    b.context.set_offline(False)
    saved(b)
    c.reload()
    expect(c.locator("#source")).to_have_value("offline version")
    c.set_input_files(
        "#md", dict(name="返回.md", mimeType="text/markdown", buffer=sample)
    )
    expect(c.locator("#compare")).to_be_visible()
    c.click("#accept")
    saved(c)
    expect(c.locator("#source")).to_have_value(text)
    print("offline and file return passed")
    with app.app_context():
        assert Draft.query.count() == 1 and not Article.query.count()
    from PIL import Image
    import io
    from app.views import uploads

    buf = io.BytesIO()
    Image.new("RGB", (5, 5)).save(buf, "PNG")
    calls = []

    def put(data, suffix):
        calls.append(suffix)
        if len(calls) == 1:
            raise OSError("offline")
        return "https://example.invalid/preview-test.png"

    uploads.put_image = put
    c.locator("#source").evaluate("el=>el.setSelectionRange(0,0)")
    c.set_input_files(
        "#photo", dict(name="sample.png", mimeType="image/png", buffer=buf.getvalue())
    )
    c.locator("#jobs button").first.click()
    expect(c.locator("#jobs")).to_be_empty()
    saved(c)
    assert c.input_value("#source").count("preview-test.png") == 1 and len(calls) == 2
    print("image retry passed")
    c.evaluate(
        "() => {window.oldSet=Storage.prototype.setItem;Storage.prototype.setItem=()=>{throw Error('full')}}"
    )
    c.fill("#source", "本地存储已满")
    expect(c.locator("#sync")).to_contain_text("本机存储失败")
    c.click("#save")
    saved(c)
    print("storage failure passed")
    c.evaluate("() => {Storage.prototype.setItem=window.oldSet}")
    c.context.clear_cookies()
    c.fill("#source", "未丢失")
    c.click("#save")
    expect(c.locator("#sync")).to_contain_text("仅本机保存")
    assert c.input_value("#source") == "未丢失"
    print("expired login passed")
    c.goto(origin + "/admin/login")
    c.fill("#username", "editor")
    c.fill("#password", password)
    c.click("button[type=submit]")
    c.goto(url)
    expect(c.locator("#compare")).to_be_visible()
    c.click("#accept")
    saved(c)
    assert c.input_value("#source") == "未丢失"
    print("reopen and recover passed")
    c.fill("#source", r"测试 $\notARealCommand$")
    c.click("#save")
    saved(c)
    expect(c.locator(".prose .arithmatex")).to_be_visible()
    expect(c.locator(".math-fallback")).to_have_count(1)
    c.on("dialog", lambda d: d.accept())
    c.click("#publish")
    expect(c.locator("#alert")).to_contain_text("已发布")
    c.fill("#source", "仅在后台可见")
    c.click("#save")
    saved(c)
    with app.app_context():
        arow = Article.query.one()
        assert "仅在后台可见" not in arow.content
        assert "notARealCommand" in arow.content
    print("explicit publication and autosave isolation passed")
    c.get_by_role("link", name="返回文章管理").click()
    expect(c.locator(".inventory tbody tr")).to_have_count(1)
    expect(c.locator(".inventory")).to_contain_text("有未发布修改")
    c.screenshot(path=str(out / "articles-desktop.png"))
    c.locator(".article-tabs").get_by_text("草稿").click()
    expect(c.locator(".inventory")).to_contain_text("暂无草稿")
    print("unified inventory passed")

    c.goto(origin + "/admin/articles/new")
    c.fill("#source", "# 手打标题")
    c.locator("#source").press("Enter")
    c.keyboard.insert_text("紧接着写下的正文")
    expect(c.locator("#title")).to_have_value("手打标题")
    expect(c.locator("#source")).to_have_value("紧接着写下的正文")
    c.fill("#source", "## 小节\n\n第一段")
    expect(c.locator("#preview .prose").get_by_role("heading", name="小节")).to_have_css(
        "font-size", "26px"
    )
    c.fill("#title", "手动指定标题")
    c.fill("#source", "# 保留正文里的标题\n第二段")
    c.click("#save")
    saved(c)
    c.reload()
    expect(c.locator("#source")).to_have_value("# 保留正文里的标题\n第二段")
    expect(c.locator("#title")).to_have_value("手动指定标题")
    c.goto(origin + "/admin/articles/new")
    c.context.grant_permissions(["clipboard-read", "clipboard-write"])
    c.bring_to_front()
    c.locator("#source").focus()
    pasted = "# 粘贴标题\n\n原文😀\n\n# 后续标题"
    c.evaluate("text => navigator.clipboard.writeText(text)", pasted)
    c.locator("#source").press("ControlOrMeta+v")
    c.locator("#source").press("ControlOrMeta+s")
    saved(c)
    expect(c.locator("#title")).to_have_value("粘贴标题")
    expect(c.locator("#source")).to_have_value("原文😀\n\n# 后续标题")
    c.reload()
    expect(c.locator("#source")).to_have_value("原文😀\n\n# 后续标题")
    expect(c.locator("#title")).to_have_value("粘贴标题")
    b.goto(origin + "/admin/articles/new")
    b.set_input_files(
        "#md",
        dict(
            name="filename.md",
            mimeType="text/markdown",
            buffer="# 手机导入\r\n\r\n## 小标题\r\n正文".encode(),
        ),
    )
    expect(b.locator("#title")).to_have_value("手机导入")
    expect(b.locator("#source")).to_have_value("## 小标题\n正文")
    b.click("#save")
    saved(b)
    b.click("#toggle")
    expect(b.locator("#preview .prose").get_by_role("heading", name="小标题")).to_have_css(
        "font-size", "24px"
    )
    b.click("#toggle")
    print("typed, pasted, manual and imported titles passed")
    c.goto(origin + "/admin/articles/new")
    c.fill("#title", "版本频率")
    c.fill("#source", "第一段")
    saved(c)
    c.fill("#source", "第二段")
    saved(c)
    c.fill("[name=topic]", "新分组")
    saved(c)

    def check_history(labels):
        c.click("#more")
        c.click("#history")
        rows = c.locator("#versions > button")
        expect(rows).to_have_count(len(labels))
        for n, label in enumerate(labels):
            expect(rows.nth(n)).to_contain_text(label)
        c.locator("#actions .close").click()

    check_history(["最新草稿"])
    c.click("#save")
    saved(c)
    check_history(["手动保存"])
    c.fill("#source", "第三段")
    c.locator("#source").press("ControlOrMeta+s")
    saved(c)
    check_history(["手动保存", "手动保存"])
    c.fill("#source", "最新正文")
    saved(c)
    check_history(["最新草稿", "手动保存", "手动保存"])
    c.click("#more")
    c.click("#history")
    c.locator("#versions > button").last.click()
    c.click("#accept")
    expect(c.locator("#source")).to_have_value("第二段")
    check_history(["恢复", "手动保存", "手动保存"])
    print("rolling draft, button/shortcut checkpoints and restore passed")

    for page in (a, b):
        page.goto(origin + "/admin/books/new")
        lookup = page.get_by_role("button", name="自动填充")
        notice = page.locator("#book-search-status")
        lookup.click()
        expect(notice).to_contain_text("请先输入书名")
        page.fill("#title", "测试图书")
        page.fill("#author", "手填作者")
        endpoint = "**/admin/books/search?*"
        page.route(
            endpoint, lambda route: route.fulfill(status=500, body="<html>error</html>")
        )
        lookup.click()
        expect(notice).to_contain_text("查询失败")
        expect(page.locator("#author")).to_have_value("手填作者")
        page.unroute(endpoint)
        page.route(endpoint, lambda route: route.fulfill(json={"items": []}))
        lookup.click()
        expect(notice).to_contain_text("没有找到")
        page.unroute(endpoint)
        page.route(
            endpoint,
            lambda route: route.fulfill(
                json={
                    "items": [
                        {
                            "volumeInfo": {
                                "title": "测试图书（第二版）",
                                "authors": ["示例作者"],
                                "imageLinks": {
                                    "thumbnail": "https://cdn.weread.qq.com/weread/cover/12/123/s_123.jpg",
                                    "large": "https://cdn.weread.qq.com/weread/cover/12/123/t9_123.jpg",
                                },
                                "infoLink": "https://weread.qq.com/web/reader/test",
                            }
                        }
                    ]
                }
            ),
        )
        lookup.click()
        page.locator("#book-choices button").click()
        expect(page.locator("#title")).to_have_value("测试图书（第二版）")
        expect(page.locator("#author")).to_have_value("示例作者")
        expect(page.locator("#cover")).to_have_value(
            "https://cdn.weread.qq.com/weread/cover/12/123/t9_123.jpg"
        )
        expect(page.locator("#url")).to_have_value(
            "https://weread.qq.com/web/reader/test"
        )
        expect(page.locator(".book-switch input")).to_be_checked()
        expect(page.locator("#finished_year")).to_be_hidden()
        assert page.url.endswith("/admin/books/new")
        page.unroute(endpoint)
    print("desktop/mobile autofill, failed search, retry and selection passed")
    large = "https://cdn.weread.qq.com/weread/cover/12/123/t9_123.jpg"
    small = large.replace("/t9_", "/s_")
    a.locator('button[type="submit"]').click()
    a.wait_for_url(origin + "/admin/books")
    a.route(large, lambda route: route.fulfill(status=404))
    a.route(
        small,
        lambda route: route.fulfill(content_type="image/png", body=buf.getvalue()),
    )
    a.goto(origin + "/books?status=reading")
    expect(a.locator(".covers img")).to_have_attribute("src", small)
    expect(a.locator(".covers img")).to_be_visible()
    a.locator(".cover-link").first.click()
    expect(a.locator(".volume img")).to_have_attribute("src", small)
    a.unroute(large)
    a.route(
        large,
        lambda route: route.fulfill(content_type="image/png", body=buf.getvalue()),
    )
    a.reload()
    expect(a.locator(".volume img")).to_have_attribute("src", large)
    expect(a.locator(".volume img")).to_be_visible()
    print("HD cover selection and automatic fallback passed")
    assert not errors, errors
    browser.close()
    server.shutdown()
