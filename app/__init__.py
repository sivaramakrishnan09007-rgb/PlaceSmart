"""Application factory for Place Smart.

``create_app`` is the single place where configuration, extensions, models,
blueprints and CLI commands are wired together.
"""

import os

from flask import Flask

from app.config import BASE_DIR, CONFIG_MAP
from app.extensions import csrf, db, login_manager, migrate

# Sub-directories created inside UPLOAD_DIR (never inside static/).
UPLOAD_SUBDIRS = ("resumes", "certificates", "activities", "marksheets")


def _prepare_directories(app: Flask) -> None:
    os.makedirs(app.instance_path, exist_ok=True)
    upload_dir = app.config["UPLOAD_DIR"]
    os.makedirs(upload_dir, exist_ok=True)
    for sub in UPLOAD_SUBDIRS:
        os.makedirs(os.path.join(upload_dir, sub), exist_ok=True)


def _configure_user_loader() -> None:
    from app.models.user import User

    @login_manager.user_loader
    def load_user(user_id: str):
        try:
            return db.session.get(User, int(user_id))
        except (TypeError, ValueError):
            return None


def _register_error_handlers(app: Flask) -> None:
    """Render friendly, themed pages instead of bare Werkzeug errors."""
    from flask import render_template
    from werkzeug.exceptions import Forbidden, NotFound

    @app.errorhandler(403)
    def forbidden(error: Forbidden):  # pragma: no cover - exercised via role checks
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def not_found(error: NotFound):  # pragma: no cover
        return render_template("errors/404.html"), 404

    @app.errorhandler(500)
    def server_error(error):  # pragma: no cover
        db.session.rollback()
        return render_template("errors/500.html"), 500

    @app.errorhandler(413)
    def payload_too_large(error):
        return render_template("errors/413.html"), 413


def _register_context_processors(app: Flask) -> None:
    from datetime import date

    from app.security import role_home_endpoint

    @app.context_processor
    def inject_globals():  # pragma: no cover - trivial
        from flask_login import current_user

        home = "main.landing"
        if getattr(current_user, "is_authenticated", False):
            home = role_home_endpoint(current_user.role)
        return {"role_home_endpoint": home, "current_year": date.today().year}


def create_app(config_name: str | None = None) -> Flask:
    config_name = config_name or os.environ.get("FLASK_CONFIG", "development")
    config_object = CONFIG_MAP.get(config_name, CONFIG_MAP["default"])

    if config_name == "production" and not os.environ.get("SECRET_KEY"):
        raise RuntimeError(
            "Refusing to start in production without an explicit SECRET_KEY environment variable."
        )

    app = Flask(
        __name__,
        instance_relative_config=True,
        # templates/ and static/ live at the project root (see the style guide).
        template_folder=os.path.join(BASE_DIR, "templates"),
        static_folder=os.path.join(BASE_DIR, "static"),
    )
    app.config.from_object(config_object)
    app.config["CONFIG_NAME"] = config_name

    _prepare_directories(app)

    # --- extensions -------------------------------------------------------
    db.init_app(app)
    migrate.init_app(app, db, directory=os.path.join(app.root_path, "..", "migrations"))
    csrf.init_app(app)
    login_manager.init_app(app)
    _configure_user_loader()

    # Importing the models package registers every table on ``db.metadata``.
    from app import models  # noqa: F401

    # --- error pages + template globals -----------------------------------
    _register_error_handlers(app)
    _register_context_processors(app)

    # --- blueprints -------------------------------------------------------
    from app.blueprints import register_blueprints

    register_blueprints(app)

    # --- CLI --------------------------------------------------------------
    from app.cli import register_cli

    register_cli(app)

    return app
