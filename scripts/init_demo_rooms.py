"""Add the six initial study rooms to the normal application database."""
from contextlib import closing
from pathlib import Path

from app.database import connect_database, initialize_database

ROOT = Path(__file__).resolve().parents[1]
DATABASE = ROOT / "instance" / "studyroom.db"
ROOMS = [("A-101", 4), ("A-102", 8), ("A-103", 2),
         ("B-201", 6), ("B-202", 12), ("B-203", 10)]


def main():
    initialize_database(DATABASE)
    with closing(connect_database(DATABASE)) as db:
        db.execute("BEGIN")
        try:
            db.executemany(
                "INSERT INTO rooms (name, capacity) VALUES (?, ?) "
                "ON CONFLICT(name) DO NOTHING",
                ROOMS,
            )
            db.commit()
        except Exception:
            db.rollback()
            raise
        count = db.execute("SELECT COUNT(*) FROM rooms").fetchone()[0]
    print(f"Өрөөний бүртгэл бэлэн. Нийт өрөө: {count}")


if __name__ == "__main__":
    main()
