"""Read the 2026-12 public SQLite fixture from instance/ and test a disposable copy."""

from pathlib import Path
import os, shutil, json, tempfile
from bs4 import BeautifulSoup

root = Path(__file__).resolve().parents[1] / "instance"
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "audit.db"
    shutil.copy(root / "baseline.db", path)
    os.environ["DATABASE_URL"] = "sqlite:///" + str(path)
    os.environ["CACHE_TYPE"] = "SimpleCache"
    os.environ["SECRET_KEY"] = "audit-local"
    from app import db, create_app
    from app.models import Article, Book
    from app.migration import migrate, snapshot
    from app.catalog import notes
    from flask_migrate import upgrade, downgrade

    app = create_app("production")
    app.testing = True
    with app.app_context():
        assert (
            db.engine.dialect.name == "sqlite"
            and Path(db.engine.url.database).resolve() == path.resolve()
        )
        upgrade()
        downgrade(revision="1ccea247d32d")
        upgrade()
        # Use this same isolated connection for the CLI backup.
        app.instance_path = str(Path(tmp) / "private")
        dry = app.test_cli_runner().invoke(args=["classify"])
        assert dry.exit_code == 0
        metadata = json.loads(
            next(Path(app.instance_path).glob("catalog-*.json")).read_text()
        )
        assert len(metadata["metadata"]) == 47
        before = snapshot()
        plan = migrate()
        result = migrate(True)
        assert not result["errors"] and plan == result
        assert before == snapshot() and not migrate(True)["changes"]
        print(
            "dry-run/apply/second pass OK",
            result["counts"],
            len(before["books"]),
            len(before["series"]),
        )
        print(
            "book mapping",
            [(b.id, [n.id for n in notes(b)]) for b in Book.query if notes(b)],
        )
        assert [n.id for n in notes(db.session.get(Book, 4))] == [37, 39]
        assert [n.id for n in notes(db.session.get(Book, 14))] == [48]
        client = app.test_client()
        expected = {a["id"] for a in before["articles"]}

        def get(path):
            r = client.get(path)
            assert r.status_code == 200, (r.status_code, path)
            return BeautifulSoup(r.data, "html.parser", from_encoding="utf-8")

        def ids(path):
            return {int(x["data-id"]) for x in get(path).select("[data-id]")}

        assert ids("/archive") == expected
        assert ids("/tech") | ids("/reading") | ids("/invest") == expected
        assert len(ids("/tech?topic=论文阅读")) == 6
        assert "myomapnet" in str(get("/tech?topic=论文阅读"))
        assert len(get("/").select(".gateway")) == 3 and len(ids("/")) == 6
        assert len(get("/books?status=all").select(".cover-link")) == 31
        assert "人生是一场孤独的长跑" in get("/books/14").text
        assert "深度工作读书笔记" in get("/playground").text
        assert "Playground" in get("/blog/deep-works-reading-note").text
        checked = []
        for path in before["paths"]:
            if path in ["/sitemap.xml", "/search-data.json", "/robots.txt"]:
                assert client.get(path).status_code == 200
            else:
                soup = get(path)
                if (
                    path.startswith("/blog/")
                    and path.count("/") == 2
                    and "?" not in path
                    and path != "/blog/"
                ):
                    article = Article.query.filter_by(slug=path[6:]).one()
                    assert soup.select_one(
                        ".story h1"
                    ).text == article.title and soup.select_one(".prose").get_text(
                        strip=True
                    ), path
                    assert soup.select_one("link[rel=canonical]")["href"].endswith(path)
                    assert (
                        soup.select_one("#navigation [aria-current]")["href"]
                        == "/" + article.section
                    )
                    if article.id == 49:
                        assert (
                            len(soup.select(".arithmatex")) == 51
                            and len(soup.select(".prose img[src]")) == 4
                        )
                    if article.id == 46:
                        assert soup.select("pre code")
                elif path.startswith("/blog/"):
                    assert soup.select(".book-post"), path
                    if path.startswith("/blog/series/"):
                        assert [a["href"] for a in soup.select(".book-post h2 a")] == [
                            "/blog/the-intelligent-investor-md1",
                            "/blog/the-intelligent-investor-md2",
                        ]
            checked.append(path)
        assert snapshot() == before
        print(len(checked), "old paths OK")
        (root / "links.json").write_text(
            json.dumps(checked, ensure_ascii=False, indent=2)
        )
        print("Snapshot matches after page views")
        import logging

        logging.disable(logging.ERROR)
        try:
            downgrade(revision="1ccea247d32d")
        except SystemExit as error:
            assert error.code == 1
            print("guarded downgrade OK")
        else:
            raise AssertionError("unsafe downgrade")
        logging.disable(logging.NOTSET)
        print("done")
