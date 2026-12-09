import re
import sqlite3

from datetime import timedelta

from flask import (
    Blueprint, abort, current_app, flash, g,
    redirect, render_template, request, url_for,
)

from app.routes.auth import login_required
from app.web_db import get_db
from app.repositories.booking_repository import BookingRepository
from app.services.booking_service import (
    BookingError,
    BookingService,
    booking_datetime,
    local_now,
    parse_booking_date,
)


bp = Blueprint("booking", __name__)

STATUS_NAMES = {
    "pending": "Хүлээгдэж буй",
    "approved": "Баталгаажсан",
    "rejected": "Татгалзсан",
    "cancelled": "Цуцлагдсан",
    "completed": "Дууссан",
}

ERROR_MESSAGES = {
    "INVALID_DATE": "Захиалгын огноог зөв оруулна уу.",
    "INVALID_TIME": "Өрөөний ажиллах цаг 08:00–20:00.",
    "INVALID_DURATION": "Захиалгын хугацааг тохируулна уу.",
    "INVALID_ATTENDEES": "Хүний тоог өрөөний багтаамжид тохируулна уу.",
    "INVALID_CAPACITY": "Өрөөний багтаамжийг шалгана уу.",
    "INVALID_BOOKING_TYPE": "Захиалгын төрлийг сонгоно уу.",
    "BOOKING_IN_PAST": "Ирээдүйн огноо, цаг сонгоно уу.",
    "BOOKING_CONFLICT": "Сонгосон цаг захиалгатай байна. Өөр цаг сонгоно уу.",
    "ROOM_UNAVAILABLE": "Тухайн өрөөг ашиглах боломж хязгаарлагдсан байна.",
    "BOOKING_ALREADY_STARTED": "Захиалга эхэлсэн байна.",
    "BOOKING_NOT_FOUND": "Захиалгын мэдээлэл олдсонгүй.",
    "INVALID_TRANSITION": "Тухайн төлөвт энэ үйлдлийг хийх боломжгүй.",
    "BOOKING_NOT_ENDED": "Захиалгын хугацаа үргэлжилж байна.",
    "FORBIDDEN": "Тухайн үйлдэлд хандах эрх хүрэлцэхгүй байна.",
}


def now():
    clock = current_app.config.get("BOOKING_CLOCK", local_now)
    return clock()


def service():
    return BookingService(
        BookingRepository(get_db()),
        clock=now,
    )


def parse_time(value):
    if not re.fullmatch(r"[0-9]{2}:[0-9]{2}", value):
        raise BookingError("INVALID_TIME")

    hour, minute = map(int, value.split(":"))

    if hour > 23 or minute > 59:
        raise BookingError("INVALID_TIME")

    return hour * 60 + minute


def parse_attendees(value):
    if not re.fullmatch(r"[0-9]{1,6}", value):
        raise BookingError("INVALID_ATTENDEES")

    return int(value)


def format_time(minutes):
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def require_student():
    if g.user["role"] != "student":
        abort(403)


def booking_error(error):
    code = str(error)

    status = {
        "FORBIDDEN": 403,
        "UNAUTHENTICATED": 401,
        "BOOKING_NOT_FOUND": 404,
        "ROOM_UNAVAILABLE": 404,
        "BOOKING_CONFLICT": 409,
        "INVALID_TRANSITION": 409,
        "BOOKING_ALREADY_STARTED": 409,
    }.get(code, 400)

    return render_template(
        "error.html",
        message=ERROR_MESSAGES.get(
            code, "Захиалгын мэдээллээ шалгана уу."
        ),
    ), status


@bp.get("/rooms")
@login_required
def rooms():
    require_student()

    default_date = (
        now().date() + timedelta(days=1)
    ).isoformat()

    selected_date = request.args.get("date", default_date)
    start_text = request.args.get("start", "09:00")
    end_text = request.args.get("end", "10:00")
    attendees_text = request.args.get("attendees", "1")

    try:
        day = parse_booking_date(selected_date)
        start = parse_time(start_text)
        end = parse_time(end_text)
        attendees = parse_attendees(attendees_text)

        if attendees < 1:
            raise BookingError("INVALID_ATTENDEES")

        if not 480 <= start < end <= 1200:
            raise BookingError("INVALID_TIME")

        if booking_datetime(day, start) <= now():
            raise BookingError("BOOKING_IN_PAST")

    except BookingError as exc:
        return booking_error(exc)

    room_rows = get_db().execute(
        """
        SELECT r.*,
            NOT EXISTS (
                SELECT 1 FROM bookings AS b
                WHERE b.room_id = r.id
                  AND b.booking_date = ?
                  AND b.status IN ('pending', 'approved')
                  AND b.start_minute < ?
                  AND ? < b.end_minute
            ) AS available
        FROM rooms AS r
        WHERE r.is_active = 1
          AND r.capacity >= ?
        ORDER BY r.name
        """,
        (selected_date, end, start, attendees),
    ).fetchall()

    return render_template(
        "booking/rooms.html",
        rooms=room_rows,
        selected_date=selected_date,
        start=start_text,
        end=end_text,
        attendees=attendees,
        today=now().date().isoformat(),
    )


@bp.post("/rooms/<int:room_id>/book")
@login_required
def book(room_id):
    require_student()

    try:
        booking_id = service().create_booking(
            g.user["id"],
            room_id=room_id,
            booking_date=request.form.get("date", ""),
            start=parse_time(request.form.get("start", "")),
            end=parse_time(request.form.get("end", "")),
            booking_type=request.form.get("booking_type", ""),
            attendees=parse_attendees(
                request.form.get("attendees", "")
            ),
        )

    except BookingError as exc:
        return booking_error(exc)

    except sqlite3.OperationalError as exc:
        if getattr(exc, "sqlite_errorcode", 0) & 255 in (
            sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED
        ):
            return render_template(
                "error.html",
                message="Систем ачаалалтай байна. Түр хүлээгээд дахин оролдоно уу.",
            ), 503

        raise

    flash(f"Захиалга #{booking_id} амжилттай үүслээ.")

    return redirect(url_for("booking.my_bookings"), code=303)


@bp.get("/bookings")
@login_required
def my_bookings():
    require_student()

    rows = get_db().execute(
        """
        SELECT b.*, r.name AS room_name
        FROM bookings AS b
        JOIN rooms AS r ON r.id = b.room_id
        WHERE b.user_id = ?
        ORDER BY b.booking_date DESC,
                 b.start_minute DESC, b.id DESC
        """,
        (g.user["id"],),
    ).fetchall()

    bookings = []
    current_time = now()

    for row in rows:
        item = dict(row)

        item["start_text"] = format_time(row["start_minute"])
        item["end_text"] = format_time(row["end_minute"])
        item["status_name"] = STATUS_NAMES[row["status"]]

        day = parse_booking_date(row["booking_date"])

        item["can_cancel"] = (
            row["status"] in ("pending", "approved")
            and booking_datetime(
                day, row["start_minute"]
            ) > current_time
        )

        bookings.append(item)

    return render_template(
        "booking/my_bookings.html",
        bookings=bookings,
    )


@bp.post("/bookings/<int:booking_id>/cancel")
@login_required
def cancel(booking_id):
    require_student()

    try:
        service().change_status(
            g.user["id"], booking_id, "cancel"
        )

    except BookingError as exc:
        if str(exc) == "FORBIDDEN":
            return booking_error(
                BookingError("BOOKING_NOT_FOUND")
            )
        return booking_error(exc)

    flash("Захиалга амжилттай цуцлагдлаа.")

    return redirect(url_for("booking.my_bookings"), code=303)
