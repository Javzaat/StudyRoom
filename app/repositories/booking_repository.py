from contextlib import contextmanager


class BookingRepository:
    def __init__(self, connection):
        self.db = connection

    @contextmanager
    def transaction(self):
        self.db.execute("BEGIN IMMEDIATE")

        try:
            yield
            self.db.execute("COMMIT")
        except BaseException:
            if self.db.in_transaction:
                self.db.execute("ROLLBACK")
            raise

    def get_user(self, user_id):
        return self.db.execute(
            "SELECT id, role FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()

    def get_room(self, room_id):
        return self.db.execute(
            "SELECT * FROM rooms WHERE id = ?",
            (room_id,),
        ).fetchone()

    def get_booking(self, booking_id):
        return self.db.execute(
            "SELECT * FROM bookings WHERE id = ?",
            (booking_id,),
        ).fetchone()

    def active_intervals(self, room_id, booking_date):
        return self.db.execute(
            """
            SELECT start_minute, end_minute
            FROM bookings
            WHERE room_id = ?
              AND booking_date = ?
              AND status IN ('pending', 'approved')
            """,
            (room_id, booking_date),
        ).fetchall()

    def insert_booking(
        self,
        *,
        user_id,
        room_id,
        booking_date,
        start,
        end,
        booking_type,
        attendees,
    ):
        cursor = self.db.execute(
            """
            INSERT INTO bookings (
                user_id, room_id, booking_date,
                start_minute, end_minute,
                booking_type, attendees
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id, room_id, booking_date,
                start, end, booking_type, attendees,
            ),
        )
        return cursor.lastrowid

    def update_status(self, booking_id, status):
        self.db.execute(
            "UPDATE bookings SET status = ? WHERE id = ?",
            (status, booking_id),
        )
