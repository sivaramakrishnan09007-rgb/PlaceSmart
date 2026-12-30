"""Flask CLI commands.

    flask --app run init-db                    # create all tables
    flask --app run seed-db                    # insert sample data (idempotent)
    flask --app run reset-db --yes             # drop everything, recreate, reseed
    flask --app run create-admin               # add a Super Admin interactively
"""

import click
from flask.cli import with_appcontext

from app.extensions import db


def register_cli(app) -> None:
    app.cli.add_command(init_db)
    app.cli.add_command(seed_db)
    app.cli.add_command(reset_db)
    app.cli.add_command(create_admin)
    app.cli.add_command(export_schema)


@click.command("init-db")
@with_appcontext
def init_db():
    """Create every table (use Flask-Migrate for real schema migrations)."""
    from app import models  # noqa: F401

    db.create_all()
    click.secho(f"Tables created on {db.engine.url.render_as_string(hide_password=True)}",
                fg="green")


@click.command("seed-db")
@click.option("--reset", is_flag=True, help="Delete existing sample rows first.")
@with_appcontext
def seed_db(reset):
    """Load the documented sample dataset."""
    from app.seed import seed_all

    summary = seed_all(reset=reset)
    for line in summary:
        click.echo(line)
    click.secho("Seed complete.", fg="green")


@click.command("reset-db")
@click.option("--yes", is_flag=True, help="Skip the confirmation prompt.")
@with_appcontext
def reset_db(yes):
    """Drop all tables, recreate them and reseed (destructive)."""
    if not yes:
        click.confirm("This deletes ALL data. Continue?", abort=True)
    from app import models  # noqa: F401
    from app.seed import seed_all

    db.drop_all()
    db.create_all()
    for line in seed_all(reset=False):
        click.echo(line)
    click.secho("Database reset and reseeded.", fg="green")


@click.command("create-admin")
@click.option("--email", prompt=True)
@click.option("--password", prompt=True, hide_input=True, confirmation_prompt=True)
@with_appcontext
def create_admin(email, password):
    """Create (or promote) a Super Admin account."""
    from app.models.enums import Role
    from app.models.user import User
    from app.services.accounts import validate_password_strength

    error = validate_password_strength(password)
    if error:
        raise click.ClickException(error)

    user = User.query.filter_by(email=email.strip().lower()).first()
    if user is None:
        user = User(email=email.strip().lower(), role=Role.ADMIN)
        db.session.add(user)
    user.role = Role.ADMIN
    user.set_password(password)
    user.is_active = True
    user.unlock()
    db.session.commit()
    click.secho(f"Super Admin ready: {user.email}", fg="green")


@click.command("export-schema")
@click.option("--output", default="schema.sql", show_default=True)
@with_appcontext
def export_schema(output):
    """Write schema.sql (MySQL 8 DDL) from the SQLAlchemy metadata."""
    import os

    from sqlalchemy.dialects import mysql
    from sqlalchemy.schema import CreateIndex, CreateTable

    from app import models  # noqa: F401

    dialect = mysql.dialect()
    lines = [
        "-- ==========================================================================",
        "-- Place Smart — Smart Student Placement Selection System",
        "-- MySQL 8 schema. Generated from the SQLAlchemy metadata; regenerate with:",
        "--     flask --app run export-schema",
        "-- ==========================================================================",
        "",
        "CREATE DATABASE IF NOT EXISTS `place_smart`",
        "  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;",
        "USE `place_smart`;",
        "SET NAMES utf8mb4;",
        "",
    ]
    for table in db.metadata.sorted_tables:
        lines.append(str(CreateTable(table).compile(dialect=dialect)).strip() + ";")
        lines.append("")
        for index in sorted(table.indexes, key=lambda i: i.name or ""):
            lines.append(str(CreateIndex(index).compile(dialect=dialect)).strip() + ";")
        if table.indexes:
            lines.append("")

    path = output if os.path.isabs(output) else os.path.join(os.getcwd(), output)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines) + "\n")
    click.secho(f"schema.sql written to {path}", fg="green")
