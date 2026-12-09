from pathlib import Path
from contextlib import closing
from datetime import date, timedelta

from werkzeug.security import generate_password_hash

from app.database import (
    initialize_database,
    connect_database,
)


ROOT = Path(__file__).resolve().parents[2]
DB = ROOT / "instance" / "performance.db"

PASSWORD = "StudyRoom-Performance-2030"

assert DB.resolve() != (
    ROOT / "instance" / "studyroom.db"
).resolve()

if DB.exists():
    raise SystemExit(
        "Performance database already exists."
    )

initialize_database(DB)

rooms = [
    ("A-101", 4),
    ("A-102", 8),
    ("A-103", 2),
    ("B-201", 6),
    ("B-202", 12),
    ("B-203", 10),
]

start_day = date.today() + timedelta(days=1)

with closing(connect_database(DB)) as db:
    db.execute("BEGIN")

    db.executemany(
        "INSERT INTO rooms (name, capacity) "
        "VALUES (?, ?)",
        rooms,
    )

    for i in range(1, 51):
        user_id = db.execute(
            """
            INSERT INTO users (
                username, display_name,
                password_hash, role
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                f"perf{i:03d}",
                f"Туршилтын оюутан {i:03d}",
                generate_password_hash(PASSWORD),
                "student",
            ),
        ).lastrowid

        booking_date = (
            start_day + timedelta(days=i)
        ).isoformat()

        db.execute(
            """
            INSERT INTO bookings (
                user_id, room_id, booking_date,
                start_minute, end_minute,
                booking_type, attendees
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id, 1, booking_date,
                540, 600, "individual", 1,
            ),
        )

    db.commit()

    for table in ("users", "rooms", "bookings"):
        count = db.execute(
            f"SELECT COUNT(*) FROM {table}"
        ).fetchone()[0]

        print(f"{table}: {count}")

    result = db.execute(
        "PRAGMA integrity_check"
    ).fetchone()[0]

    print("Database integrity:", result)

    assert result == "ok"

csv_path = DB.parent / "performance_users.csv"

csv_path.write_text(
    "".join(
        f"perf{i:03d},{PASSWORD}\n"
        for i in range(1, 51)
    ),
    encoding="utf-8",
)

print("Search date:", start_day.isoformat())
print("Performance database:", DB)
print("Test accounts:", csv_path)
print("Seed result: PASS")
