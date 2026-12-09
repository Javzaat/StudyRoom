import re
import sqlite3

from functools import wraps
from secrets import token_hex

import click

from flask import (
    Blueprint, flash, g, redirect,
    render_template, request, session, url_for,
)
from flask.cli import with_appcontext
from werkzeug.security import (
    check_password_hash,
    generate_password_hash,
)

from app.web_db import get_db


bp = Blueprint("auth", __name__)

USERNAME_PATTERN = re.compile(r"[A-Za-z0-9_.]{3,32}")
DUMMY_HASH = generate_password_hash(token_hex(32))


def validate_registration(username, display_name, password):
    if not USERNAME_PATTERN.fullmatch(username):
        return "Хэрэглэгчийн нэр 3–32 тэмдэгттэй байна."

    if not 2 <= len(display_name) <= 80:
        return "Нэрээ 2–80 тэмдэгтэд багтаан оруулна уу."

    if not 15 <= len(password) <= 128:
        return "Нууц үг 15–128 тэмдэгттэй байна."

    return None


def create_user(username, display_name, password, role="student"):
    return get_db().execute(
        """
        INSERT INTO users (
            username, display_name, password_hash, role
        )
        VALUES (?, ?, ?, ?)
        """,
        (
            username,
            display_name,
            generate_password_hash(password),
            role,
        ),
    ).lastrowid


@bp.before_app_request
def load_logged_in_user():
    user_id = session.get("user_id")

    g.user = None

    if user_id is not None:
        g.user = get_db().execute(
            """
            SELECT id, username, display_name, role
            FROM users
            WHERE id = ?
            """,
            (user_id,),
        ).fetchone()


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            return redirect(url_for("auth.login"))

        return view(*args, **kwargs)

    return wrapped


@bp.route("/register", methods=["GET", "POST"])
def register():
    if g.user is not None:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        username = request.form.get("username", "").strip().lower()
        display_name = request.form.get("display_name", "").strip()
        password = request.form.get("password", "")

        error = validate_registration(
            username, display_name, password
        )

        if error:
            return render_template(
                "auth/register.html", error=error
            ), 400

        try:
            create_user(username, display_name, password)

        except sqlite3.IntegrityError as exc:
            if exc.sqlite_errorcode != sqlite3.SQLITE_CONSTRAINT_UNIQUE:
                raise

            return render_template(
                "auth/register.html",
                error="Энэ хэрэглэгчийн нэр бүртгэлтэй байна.",
            ), 409

        flash("Бүртгэл амжилттай. Системд нэвтэрнэ үү.")

        return redirect(url_for("auth.login"))

    return render_template("auth/register.html")


@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.user is not None:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        username = request.form.get("username", "").strip().lower()
        password = request.form.get("password", "")

        user = get_db().execute(
            "SELECT * FROM users WHERE username = ?",
            (username,),
        ).fetchone()

        stored_hash = (
            user["password_hash"] if user else DUMMY_HASH
        )

        password_ok = (
            1 <= len(password) <= 128
            and check_password_hash(stored_hash, password)
        )

        if user is None or not password_ok:
            return render_template(
                "auth/login.html",
                error="Хэрэглэгчийн нэр эсвэл нууц үг буруу байна.",
            ), 401

        session.clear()
        session["user_id"] = user["id"]
        session.permanent = True

        return redirect(url_for("dashboard"))

    return render_template("auth/login.html")


@bp.post("/logout")
@login_required
def logout():
    session.clear()

    return redirect(url_for("auth.login"))


@click.command("create-admin")
@click.option("--username", prompt=True)
@click.option("--display-name", prompt=True)
@click.password_option()
@with_appcontext
def create_admin(username, display_name, password):
    username = username.strip().lower()
    display_name = display_name.strip()

    error = validate_registration(
        username, display_name, password
    )

    if error:
        raise click.ClickException(error)

    try:
        create_user(
            username, display_name, password, role="admin"
        )
    except sqlite3.IntegrityError as exc:
        if exc.sqlite_errorcode != sqlite3.SQLITE_CONSTRAINT_UNIQUE:
            raise

        raise click.ClickException(
            "Хэрэглэгчийн нэр бүртгэлтэй байна."
        ) from exc

    click.echo("Админы бүртгэл амжилттай.")
