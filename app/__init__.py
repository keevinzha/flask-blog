from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_migrate import Migrate
from flask_caching import Cache
from config import config
from flask_wtf.csrf import CSRFProtect
from flask import send_from_directory, request
from pathlib import Path

csrf = CSRFProtect()
db = SQLAlchemy()
login_manager = LoginManager()
migrate = Migrate()
cache = Cache()


def create_app(config_name="default"):
    app = Flask(__name__)
    app.config.from_object(config[config_name])

    csrf.init_app(app)
    db.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = "admin.login"
    migrate.init_app(app, db)
    cache.init_app(app)

    from app.views.writing import writing
    from app.catalog import SECTIONS, header_cat
    from app.migration import classify

    app.register_blueprint(writing)
    app.cli.add_command(classify)
    app.add_template_global(header_cat)

    vendor = Path(app.root_path).parent / "node_modules"

    @app.get("/assets/mathjax/<path:filename>")
    def math_assets(filename):
        return send_from_directory(vendor / "mathjax" / "es5", filename)

    @app.get("/assets/rough.js")
    def rough():
        return send_from_directory(vendor / "roughjs" / "bundled", "rough.js")

    @app.context_processor
    def inject_globals():
        return dict(
            site_title="猫窝",
            site_logo=None,
            sections=SECTIONS,
            mathjax_src="/assets/mathjax/tex-chtml.js",
            nav_items=[(k, v[0]) for k, v in SECTIONS.items()]
            + [("playground", "Playground"), ("archive", "归档"), ("about", "关于")],
            copyright="2026 © keevinzha",
            icp="蒙ICP备2022001190号-1",
        )

    from app.views.sections import main as main_blueprint
    from app.views.blog import blog as blog_blueprint
    from app.views.admin import admin as admin_blueprint

    app.register_blueprint(main_blueprint)
    app.register_blueprint(blog_blueprint, url_prefix="/blog")
    app.register_blueprint(admin_blueprint, url_prefix="/admin")

    @app.after_request
    def private_admin(response):
        if request.path.startswith("/admin/"):
            response.headers["Cache-Control"] = "private, no-store"
            # HTTPS writes need a Referer for Flask-WTF. Keep admin URLs off other origins.
            response.headers["Referrer-Policy"] = "same-origin"
            response.headers["X-Robots-Tag"] = "noindex"
        return response

    return app
