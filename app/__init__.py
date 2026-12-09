import os

from datetime import timedelta
from pathlib import Path

from flask import Flask, abort, g, redirect, render_template, url_for
from flask_wtf.csrf import CSRFError, CSRFProtect

from app.database import initialize_database


def create_app(test_config=None):
    app = Flask(__name__, instance_relative_config=True)

    app.config.from_mapping(
        SECRET_KEY=os.environ.get("STUDYROOM_SECRET_KEY"),
        DATABASE=str(Path(app.instance_path) / "studyroom.db"),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=(
            os.environ.get("STUDYROOM_HTTPS") == "1"
        ),
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
        MAX_CONTENT_LENGTH=64 * 1024,
    )

    if test_config is not None:
        app.config.update(test_config)

    if not app.config["SECRET_KEY"]:
        key_path = Path(app.instance_path) / "secret_key"
        app.config["SECRET_KEY"] = key_path.read_text().strip()

    initialize_database(app.config["DATABASE"])

    CSRFProtect(app)

    from app.web_db import close_db
    app.teardown_appcontext(close_db)

    from app.routes.auth import bp, login_required, create_admin
    app.register_blueprint(bp)

    from app.routes.booking import bp as booking_bp
    app.register_blueprint(booking_bp)

    from app.routes.admin import bp as management_bp, render_admin
    app.register_blueprint(management_bp)
    app.cli.add_command(create_admin)

    @app.get("/")
    def index():
        if g.user is None:
            return redirect(url_for("auth.login"))

        return redirect(url_for("dashboard"))

    @app.get("/dashboard")
    @login_required
    def dashboard():
        return render_template("dashboard.html")

    @app.get("/admin")
    @login_required
    def admin():
        if g.user["role"] != "admin":
            abort(403)

        return render_admin()

    @app.errorhandler(CSRFError)
    def csrf_error(error):
        return render_template(
            "error.html",
            message="Хүсэлтийн баталгаажуулалт амжилтгүй. Хуудсаа шинэчилнэ үү.",
        ), 400

    @app.errorhandler(403)
    def forbidden(error):
        return render_template(
            "error.html",
            message="Энэ хэсэгт хандах эрх хүрэлцэхгүй байна.",
        ), 403

    @app.after_request
    def security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Cache-Control"] = "no-store"

        return response

    @app.get("/health")
    def health():
        import sqlite3
        from contextlib import closing

        try:
            uri = (
                Path(app.config["DATABASE"])
                .resolve().as_uri() + "?mode=ro"
            )

            with closing(sqlite3.connect(
                uri, uri=True, timeout=0.5
            )) as db:
                db.execute(
                    "SELECT 1 FROM users LIMIT 1"
                ).fetchone()
                db.execute(
                    "SELECT 1 FROM rooms LIMIT 1"
                ).fetchone()
                db.execute(
                    "SELECT 1 FROM bookings LIMIT 1"
                ).fetchone()

        except (sqlite3.Error, OSError):
            return {
                "status": "unavailable"
            }, 503

        return {"status": "ok"}, 200

    return app
