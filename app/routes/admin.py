import re
import sqlite3

from flask import (
    Blueprint, abort, flash, g, redirect,
    render_template, request, url_for,
)

from app.web_db import get_db
from app.routes.booking import (
    STATUS_NAMES, booking_error,
    format_time, now, service,
)
from app.repositories.booking_repository import BookingRepository
from app.services.booking_service import (
    BookingError, booking_datetime, parse_booking_date,
)


bp = Blueprint("management", __name__, url_prefix="/admin")


@bp.before_request
def require_admin():
    if g.user is None:
        return redirect(url_for("auth.login"))

    if g.user["role"] != "admin":
        abort(403)


def error_response(message, status=400):
    return render_template(
        "error.html", message=message
    ), status


def room_fields():
    name = request.form.get("name", "").strip()
    capacity = request.form.get("capacity", "")

    if not 1 <= len(name) <= 80:
        raise ValueError("Өрөөний нэрийг 1–80 тэмдэгтэд багтаана уу.")

    if not re.fullmatch(r"[0-9]{1,19}", capacity):
        raise ValueError("Багтаамжийг эерэг бүхэл тоогоор оруулна уу.")

    capacity = int(capacity)

    if not 1 <= capacity <= 9223372036854775807:
        raise ValueError("Өрөөний багтаамжийн утгыг шалгана уу.")

    return name, capacity


def has_active_bookings(db, room_id):
    current = now()
    day = current.date().isoformat()
    minute = current.hour * 60 + current.minute

    return db.execute(
        """
        SELECT EXISTS (
            SELECT 1
            FROM bookings
            WHERE room_id = ?
              AND status IN ('pending', 'approved')
              AND (
                  booking_date > ?
                  OR (
                      booking_date = ?
                      AND end_minute > ?
                  )
              )
        )
        """,
        (room_id, day, day, minute),
    ).fetchone()[0] == 1


def render_admin():
    db = get_db()
    current = now()

    rooms = db.execute(
        "SELECT * FROM rooms ORDER BY name"
    ).fetchall()

    rows = db.execute(
        """
        SELECT b.*, r.name AS room_name,
               u.display_name, u.username
        FROM bookings AS b
        JOIN rooms AS r ON r.id = b.room_id
        JOIN users AS u ON u.id = b.user_id
        ORDER BY
            CASE b.status WHEN 'pending' THEN 0 ELSE 1 END,
            b.booking_date DESC,
            b.start_minute DESC,
            b.id DESC
        """
    ).fetchall()

    bookings = []

    for row in rows:
        item = dict(row)
        day = parse_booking_date(row["booking_date"])

        start = booking_datetime(day, row["start_minute"])
        end = booking_datetime(day, row["end_minute"])

        item["start_text"] = format_time(row["start_minute"])
        item["end_text"] = format_time(row["end_minute"])
        item["status_name"] = STATUS_NAMES[row["status"]]

        item["can_decide"] = (
            row["status"] == "pending" and current < start
        )

        item["can_complete"] = (
            row["status"] == "approved" and current >= end
        )

        bookings.append(item)

    return render_template(
        "admin.html",
        rooms=rooms,
        bookings=bookings,
        active_count=sum(r["is_active"] for r in rooms),
        pending_count=sum(
            b["can_decide"] for b in bookings
        ),
    )


@bp.post("/rooms/create")
def create_room():
    try:
        name, capacity = room_fields()

        get_db().execute(
            """
            INSERT INTO rooms (name, capacity)
            VALUES (?, ?)
            """,
            (name, capacity),
        )

    except ValueError as exc:
        return error_response(str(exc))

    except sqlite3.IntegrityError as exc:
        if exc.sqlite_errorcode != sqlite3.SQLITE_CONSTRAINT_UNIQUE:
            raise

        return error_response(
            "Энэ нэртэй өрөө бүртгэлтэй байна.", 409
        )

    flash("Шинэ өрөө амжилттай нэмэгдлээ.")

    return redirect(url_for("admin"), code=303)


@bp.post("/rooms/<int:room_id>/update")
def update_room(room_id):
    try:
        name, capacity = room_fields()
        active = request.form.get("is_active", "")

        if active not in ("0", "1"):
            raise ValueError("Өрөөний төлөвийг сонгоно уу.")

        active = int(active)

    except ValueError as exc:
        return error_response(str(exc))

    db = get_db()
    repo = BookingRepository(db)

    try:
        with repo.transaction():
            room = repo.get_room(room_id)

            if room is None:
                abort(404)

            changed = (
                capacity != room["capacity"]
                or active != room["is_active"]
            )

            if changed and has_active_bookings(db, room_id):
                return error_response(
                    "Идэвхтэй захиалгууд дууссаны дараа "
                    "өрөөний багтаамж, төлөвийг өөрчлөх боломжтой.",
                    409,
                )

            db.execute(
                """
                UPDATE rooms
                SET name = ?, capacity = ?, is_active = ?
                WHERE id = ?
                """,
                (name, capacity, active, room_id),
            )

    except sqlite3.IntegrityError as exc:
        if exc.sqlite_errorcode != sqlite3.SQLITE_CONSTRAINT_UNIQUE:
            raise

        return error_response(
            "Энэ нэртэй өрөө бүртгэлтэй байна.", 409
        )

    flash("Өрөөний мэдээлэл шинэчлэгдлээ.")

    return redirect(url_for("admin"), code=303)


@bp.post("/bookings/<int:booking_id>/<action>")
def change_booking_status(booking_id, action):
    if action not in ("approve", "reject", "complete"):
        abort(400)

    try:
        service().change_status(
            g.user["id"], booking_id, action
        )

    except BookingError as exc:
        return booking_error(exc)

    messages = {
        "approve": "Захиалга баталгаажлаа.",
        "reject": "Захиалгыг татгалзсан төлөвт шилжүүллээ.",
        "complete": "Захиалга дууссан төлөвт шилжлээ.",
    }

    flash(messages[action])

    return redirect(url_for("admin"), code=303)
