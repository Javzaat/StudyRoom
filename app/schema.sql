CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    username TEXT NOT NULL COLLATE NOCASE UNIQUE,
    display_name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'student'
        CHECK (role IN ('student', 'admin'))
);

CREATE TABLE IF NOT EXISTS rooms (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL COLLATE NOCASE UNIQUE,
    capacity INTEGER NOT NULL
        CHECK (typeof(capacity) = 'integer' AND capacity > 0),
    is_active INTEGER NOT NULL DEFAULT 1
        CHECK (is_active IN (0, 1))
);

CREATE TABLE IF NOT EXISTS bookings (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    room_id INTEGER NOT NULL REFERENCES rooms(id),

    booking_date TEXT NOT NULL
        CHECK (
            date(booking_date, '+0 days') IS NOT NULL
            AND booking_date = date(booking_date, '+0 days')
        ),

    start_minute INTEGER NOT NULL,
    end_minute INTEGER NOT NULL,

    booking_type TEXT NOT NULL
        CHECK (booking_type IN ('individual', 'group')),

    attendees INTEGER NOT NULL
        CHECK (typeof(attendees) = 'integer' AND attendees > 0),

    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (
            status IN (
                'pending', 'approved', 'rejected',
                'cancelled', 'completed'
            )
        ),

    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CHECK (
        typeof(start_minute) = 'integer'
        AND typeof(end_minute) = 'integer'
        AND 480 <= start_minute
        AND start_minute < end_minute
        AND end_minute <= 1200
    )
);

CREATE INDEX IF NOT EXISTS idx_bookings_room_date
ON bookings(room_id, booking_date, status);

CREATE INDEX IF NOT EXISTS idx_bookings_user
ON bookings(user_id);

CREATE TRIGGER IF NOT EXISTS prevent_booking_overlap_insert
BEFORE INSERT ON bookings
WHEN NEW.status IN ('pending', 'approved')
BEGIN
    SELECT RAISE(ABORT, 'BOOKING_CONFLICT')
    WHERE EXISTS (
        SELECT 1
        FROM bookings AS b
        WHERE b.room_id = NEW.room_id
          AND b.booking_date = NEW.booking_date
          AND b.status IN ('pending', 'approved')
          AND b.start_minute < NEW.end_minute
          AND NEW.start_minute < b.end_minute
    );
END;

CREATE TRIGGER IF NOT EXISTS prevent_booking_overlap_update
BEFORE UPDATE OF
    room_id, booking_date, start_minute, end_minute, status
ON bookings
WHEN NEW.status IN ('pending', 'approved')
BEGIN
    SELECT RAISE(ABORT, 'BOOKING_CONFLICT')
    WHERE EXISTS (
        SELECT 1
        FROM bookings AS b
        WHERE b.id <> OLD.id
          AND b.room_id = NEW.room_id
          AND b.booking_date = NEW.booking_date
          AND b.status IN ('pending', 'approved')
          AND b.start_minute < NEW.end_minute
          AND NEW.start_minute < b.end_minute
    );
END;
