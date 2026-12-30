"""Blueprint registry.

Each phase adds its blueprint here so ``create_app`` stays a one-liner.
"""


def register_blueprints(app) -> None:
    from app.blueprints.admin import admin_bp
    from app.blueprints.auth import auth_bp
    from app.blueprints.files import files_bp
    from app.blueprints.main import main_bp
    from app.blueprints.officer import officer_bp
    from app.blueprints.student import student_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(files_bp)
    app.register_blueprint(student_bp)
    app.register_blueprint(officer_bp)
    app.register_blueprint(admin_bp)
