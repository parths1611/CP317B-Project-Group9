"""Database layer for the Car Rental System (SQLite).

Holds the schema, demo seed data, and the reservation availability check
used by UI-03 (Reserve a Car) and functional requirement #10.
"""
import csv
import io
import sqlite3
from datetime import date, datetime, time, timedelta

from flask import current_app, g
from werkzeug.security import check_password_hash, generate_password_hash

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL,
    email         TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('customer', 'staff'))
);

CREATE TABLE IF NOT EXISTS vehicles (
    id           TEXT PRIMARY KEY,              -- e.g. V001
    name         TEXT NOT NULL,
    type         TEXT NOT NULL,                 -- Sedan, SUV, Hatchback, Truck
    category     TEXT NOT NULL,                 -- Economy, Standard, Premium, Luxury
    price_per_day INTEGER NOT NULL,
    seats        INTEGER NOT NULL,
    transmission TEXT NOT NULL,
    fuel_type    TEXT NOT NULL,
    mileage_km   INTEGER NOT NULL,
    status       TEXT NOT NULL DEFAULT 'Available'
                 CHECK (status IN ('Available', 'Maintenance')),
    last_service_km INTEGER NOT NULL DEFAULT 0     -- odometer at last service (REP-02)
);

CREATE TABLE IF NOT EXISTS reservations (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users(id),
    vehicle_id  TEXT NOT NULL REFERENCES vehicles(id),
    pickup_date TEXT NOT NULL,                  -- ISO yyyy-mm-dd
    return_date TEXT NOT NULL,
    total_price INTEGER NOT NULL,
    status      TEXT NOT NULL DEFAULT 'Confirmed'
                CHECK (status IN ('Confirmed', 'Cancelled')),
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    km_driven   INTEGER,                        -- logged by staff when the car is returned (REP-02)
    chauffeur_total INTEGER NOT NULL DEFAULT 0  -- part of total_price that's for the chauffeur (UI-08)
);

-- UI-08: one row per day a booking has a chauffeur. Limited drivers per day.
CREATE TABLE IF NOT EXISTS chauffeur_days (
    reservation_id INTEGER NOT NULL REFERENCES reservations(id),
    day            TEXT NOT NULL,               -- ISO yyyy-mm-dd, a day of the rental
    PRIMARY KEY (reservation_id, day)
);

-- Reservation IDs display as R-1001, R-1002, ...
INSERT OR IGNORE INTO sqlite_sequence (name, seq) VALUES ('reservations', 1000);
"""

TYPES = ["Sedan", "SUV", "Hatchback", "Truck"]
CATEGORIES = ["Economy", "Standard", "Premium", "Luxury"]

SEED_VEHICLES = [
    # id, name, type, category, price, seats, transmission, fuel, mileage, status
    ("V001", "Toyota Camry", "Sedan", "Economy", 45, 5, "Automatic", "Petrol", 28000, "Available"),
    ("V002", "Honda CR-V", "SUV", "Standard", 65, 5, "Automatic", "Petrol", 34500, "Available"),
    ("V003", "Ford Explorer", "SUV", "Premium", 85, 7, "Automatic", "Petrol", 41200, "Available"),
    ("V004", "BMW 3 Series", "Sedan", "Luxury", 120, 5, "Automatic", "Petrol", 18900, "Available"),
    ("V005", "Toyota RAV4", "SUV", "Standard", 70, 5, "Automatic", "Hybrid", 22300, "Available"),
    ("V006", "Volkswagen Golf", "Hatchback", "Economy", 38, 5, "Manual", "Petrol", 52700, "Maintenance"),
    ("V007", "Hyundai Elantra", "Sedan", "Economy", 42, 5, "Automatic", "Petrol", 15400, "Available"),
    ("V008", "Kia Sportage", "SUV", "Standard", 62, 5, "Automatic", "Petrol", 27800, "Available"),
    ("V009", "Mazda3 Sport", "Hatchback", "Standard", 48, 5, "Automatic", "Petrol", 19600, "Available"),
    ("V010", "Ford F-150", "Truck", "Premium", 95, 5, "Automatic", "Petrol", 38100, "Available"),
]

# Odometer reading at each car's last service. Service is due every 10,000 km,
# so the demo has a mix of OK, "Service soon" and "Service due" cars.
SEED_LAST_SERVICE_KM = {
    "V001": 19600, "V002": 31000, "V003": 30800, "V004": 15000, "V005": 20000,
    "V006": 42100, "V007": 10000, "V008": 24000, "V009": 18500, "V010": 29600,
}

SEED_USERS = [
    # name, email, password, role
    ("Jane Doe", "customer@example.com", "password123", "customer"),
    ("Michael Brown", "michael@example.com", "password123", "customer"),
    ("Sara Lee", "sara@example.com", "password123", "customer"),
    ("Chris Park", "chris@example.com", "password123", "customer"),
    ("J. Smith", "staff@example.com", "staff123", "staff"),
]


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


# Columns added after Sprint 1. CREATE TABLE IF NOT EXISTS leaves an existing
# car_rental.db alone, so older database files get the new columns here.
MIGRATIONS = [
    ("vehicles", "last_service_km", "INTEGER NOT NULL DEFAULT 0"),
    ("reservations", "km_driven", "INTEGER"),
    ("reservations", "chauffeur_total", "INTEGER NOT NULL DEFAULT 0"),
]


def migrate(db):
    for table, column, decl in MIGRATIONS:
        columns = [row[1] for row in db.execute(f"PRAGMA table_info({table})")]
        if column not in columns:
            db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")
            if column == "last_service_km":  # no history yet: treat every car as just serviced
                db.execute("UPDATE vehicles SET last_service_km = mileage_km")


def init_db(seed=True):
    db = get_db()
    db.executescript(SCHEMA)
    migrate(db)
    if seed and db.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        seed_db(db)
    db.commit()


def seed_db(db):
    for name, email, pw, role in SEED_USERS:
        db.execute(
            "INSERT INTO users (name, email, password_hash, role) VALUES (?, ?, ?, ?)",
            (name, email, generate_password_hash(pw), role),
        )
    db.executemany(
        "INSERT INTO vehicles (id, name, type, category, price_per_day, seats, transmission,"
        " fuel_type, mileage_km, status) VALUES (?,?,?,?,?,?,?,?,?,?)", SEED_VEHICLES)
    db.executemany("UPDATE vehicles SET last_service_km = ? WHERE id = ?",
                   [(km, vid) for vid, km in SEED_LAST_SERVICE_KM.items()])

    # Reservations relative to today so the staff dashboard always has data.
    t = date.today()
    d = lambda n: (t + timedelta(days=n)).isoformat()  # noqa: E731
    seed_res = [
        # user_id, vehicle, pickup, return, status, km driven (None = not returned/logged yet)
        (2, "V008", d(-80), d(-75), "Confirmed", 640),   # older rentals for the REP-02 report
        (3, "V010", d(-62), d(-57), "Confirmed", 910),
        (2, "V002", d(-50), d(-44), "Confirmed", 720),
        (1, "V004", d(-40), d(-37), "Confirmed", 412),   # Jane's past rentals (UI-04 history)
        (4, "V009", d(-33), d(-29), "Confirmed", 350),
        (3, "V003", d(-28), d(-21), "Confirmed", 1150),
        (1, "V005", d(-25), d(-22), "Confirmed", 538),
        (2, "V010", d(-19), d(-14), "Confirmed", 780),
        (1, "V007", d(-15), d(-12), "Cancelled", None),
        (3, "V008", d(-12), d(-8), "Confirmed", 460),
        (4, "V002", d(-10), d(-6), "Confirmed", 520),
        (4, "V003", d(-6), d(-3), "Confirmed", None),    # returned, km still to log (REP-02)
        (3, "V002", d(-2), d(1), "Confirmed", None),     # active today
        (2, "V004", d(-1), d(2), "Confirmed", None),     # active today
        (1, "V001", d(0), d(3), "Confirmed", None),      # picks up today
        (3, "V005", d(2), d(5), "Confirmed", None),      # upcoming
        (1, "V002", d(5), d(9), "Confirmed", None),      # upcoming
    ]
    for uid, vid, p, r, status, km in seed_res:
        price = db.execute("SELECT price_per_day FROM vehicles WHERE id = ?", (vid,)).fetchone()[0]
        days = (date.fromisoformat(r) - date.fromisoformat(p)).days
        db.execute(
            "INSERT INTO reservations (user_id, vehicle_id, pickup_date, return_date, total_price,"
            " status, km_driven) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (uid, vid, p, r, price * days, status, km),
        )
    # UI-08: chauffeur days on a few bookings, as (customer, car, pickup, chauffeur days).
    for uid, vid, p, driver_days in [
        (2, "V004", d(-1), [d(0), d(1)]),   # Michael's BMW: driver today and tomorrow
        (3, "V005", d(2), [d(3)]),          # Sara's upcoming RAV4
        (4, "V002", d(-10), [d(-8)]),       # Chris, a past rental (for the REP-03 report)
    ]:
        rid = db.execute("SELECT id FROM reservations WHERE user_id = ? AND vehicle_id = ? AND pickup_date = ?",
                         (uid, vid, p)).fetchone()[0]
        db.executemany("INSERT INTO chauffeur_days (reservation_id, day) VALUES (?, ?)",
                       [(rid, day) for day in driver_days])
        extra = CHAUFFEUR_RATE * len(driver_days)
        db.execute("UPDATE reservations SET chauffeur_total = ?, total_price = total_price + ? WHERE id = ?",
                   (extra, extra, rid))


# ---------------------------------------------------------------------------
# Availability (FR-10: prevent conflicting or duplicate bookings)
# ---------------------------------------------------------------------------
# Two rentals overlap when one starts before the other ends. Return day is the
# hand-back day, so a car returned on the 15th can be picked up again on the 15th.
OVERLAP_SQL = """
    SELECT 1 FROM reservations r
    WHERE r.vehicle_id = {vid}
      AND r.status = 'Confirmed'
      AND r.pickup_date < :return_date
      AND r.return_date > :pickup_date
"""


def is_vehicle_available(db, vehicle_id, pickup, ret):
    vehicle = db.execute("SELECT status FROM vehicles WHERE id = ?", (vehicle_id,)).fetchone()
    if vehicle is None or vehicle["status"] != "Available":
        return False
    clash = db.execute(
        OVERLAP_SQL.format(vid=":vid"),
        {"vid": vehicle_id, "pickup_date": pickup, "return_date": ret},
    ).fetchone()
    return clash is None


def search_available(db, pickup, ret, vtype=None, category=None):
    """UI-01: vehicles matching type/category that are free for the whole period."""
    sql = f"""
        SELECT v.* FROM vehicles v
        WHERE v.status = 'Available'
          AND NOT EXISTS ({OVERLAP_SQL.format(vid="v.id")})
    """
    params = {"pickup_date": pickup, "return_date": ret}
    if vtype:
        sql += " AND v.type = :vtype"
        params["vtype"] = vtype
    if category:
        sql += " AND v.category = :category"
        params["category"] = category
    sql += " ORDER BY v.price_per_day"
    return db.execute(sql, params).fetchall()


class VehicleUnavailable(Exception):
    pass


def create_reservation(db, user_id, vehicle_id, pickup, ret, driver_days=()):
    """UI-03: check availability and insert in one locked transaction, so two
    customers booking the same car at the same moment can't both succeed.
    UI-08: `driver_days` are the rental days the customer wants a chauffeur on;
    they're checked against the number of drivers in the same transaction."""
    days = (date.fromisoformat(ret) - date.fromisoformat(pickup)).days
    driver_days = sorted(set(driver_days))
    db.execute("BEGIN IMMEDIATE")
    try:
        if not is_vehicle_available(db, vehicle_id, pickup, ret):
            raise VehicleUnavailable(vehicle_id)
        check_driver_days(db, driver_days, pickup, ret, ignore_id=None)
        price = db.execute(
            "SELECT price_per_day FROM vehicles WHERE id = ?", (vehicle_id,)
        ).fetchone()[0]
        chauffeur = CHAUFFEUR_RATE * len(driver_days)
        cur = db.execute(
            "INSERT INTO reservations (user_id, vehicle_id, pickup_date, return_date, total_price,"
            " chauffeur_total) VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, vehicle_id, pickup, ret, price * days + chauffeur, chauffeur),
        )
        db.executemany("INSERT INTO chauffeur_days (reservation_id, day) VALUES (?, ?)",
                       [(cur.lastrowid, day) for day in driver_days])
        db.commit()
        return cur.lastrowid
    except Exception:
        db.rollback()
        raise


# ---------------------------------------------------------------------------
# Rental history (UI-04)
# ---------------------------------------------------------------------------
HISTORY_STATUSES = ["Active", "Completed", "Cancelled"]


def rental_status(rental, today):
    """Where a reservation stands on `today`: Cancelled, Completed, Active or Upcoming."""
    if rental["status"] == "Cancelled":
        return "Cancelled"
    if rental["return_date"] < today:
        return "Completed"
    if rental["pickup_date"] <= today:
        return "Active"
    return "Upcoming"


def rental_history(db, user_id, today):
    """A customer's current and past rentals, newest first. Upcoming bookings
    belong to My Reservations (UI-05), so they're left out unless cancelled."""
    rows = db.execute(
        """
        SELECT r.*, v.name AS vehicle, v.type, v.category,
               CAST(julianday(r.return_date) - julianday(r.pickup_date) AS INTEGER) AS days
        FROM reservations r
        JOIN vehicles v ON v.id = r.vehicle_id
        WHERE r.user_id = :uid
          AND (r.status = 'Cancelled' OR r.pickup_date <= :today)
        ORDER BY r.pickup_date DESC, r.id DESC
        """,
        {"uid": user_id, "today": today},
    ).fetchall()
    return [dict(r, rental_status=rental_status(r, today)) for r in rows]


# ---------------------------------------------------------------------------
# Manage reservations (UI-05)
# ---------------------------------------------------------------------------
# Cars are collected at 10:00 on the pickup day. Free cancellation ends 24 hours
# before that, so a booking picked up on the 15th can be cancelled until 10:00 on the 14th.
PICKUP_TIME = time(10, 0)
CANCEL_NOTICE = timedelta(hours=24)

RESERVATION_SQL = """
    SELECT r.*, v.name AS vehicle, v.type, v.category, v.price_per_day,
           CAST(julianday(r.return_date) - julianday(r.pickup_date) AS INTEGER) AS days
    FROM reservations r
    JOIN vehicles v ON v.id = r.vehicle_id
"""


class CannotCancel(Exception):
    pass


def cancel_deadline(pickup_date):
    return datetime.combine(date.fromisoformat(pickup_date), PICKUP_TIME) - CANCEL_NOTICE


def cancel_block_reason(rental, now=None):
    """Why this booking can't be cancelled right now, or None if it can."""
    now = now or datetime.now()
    if rental["status"] == "Cancelled":
        return "This reservation is already cancelled."
    if now >= cancel_deadline(rental["pickup_date"]):
        return "Reservations can only be cancelled up to 24 hours before pickup."
    return None


def _with_status(row, now):
    return dict(row,
                rental_status=rental_status(row, now.date().isoformat()),
                can_cancel=cancel_block_reason(row, now) is None,
                can_change=change_block_reason(row, now) is None,
                cancel_deadline=cancel_deadline(row["pickup_date"]),
                # the rate this booking was made at (staff price changes don't affect it)
                daily_rate=car_total(row) // row["days"] if row["days"] else row["price_per_day"])


def get_reservation(db, reservation_id, user_id, now=None):
    """One of the customer's own reservations, or None if it's missing or someone else's."""
    row = db.execute(RESERVATION_SQL + " WHERE r.id = ? AND r.user_id = ?",
                     (reservation_id, user_id)).fetchone()
    if row is None:
        return None
    return dict(_with_status(row, now or datetime.now()), driver_days=chauffeur_days_for(db, row["id"]))


def my_reservations(db, user_id, now=None):
    """UI-05: upcoming and active bookings (soonest first), plus the 3 most recent past ones."""
    now = now or datetime.now()
    rows = [dict(_with_status(r, now), driver_days=chauffeur_days_for(db, r["id"])) for r in db.execute(
        RESERVATION_SQL + " WHERE r.user_id = ? ORDER BY r.pickup_date, r.id", (user_id,))]
    current = [r for r in rows if r["rental_status"] in ("Upcoming", "Active")]
    past = [r for r in reversed(rows) if r["rental_status"] in ("Completed", "Cancelled")][:3]
    return current, past


def cancel_reservation(db, reservation_id, user_id, now=None):
    """UI-05: cancel the customer's own booking. Once cancelled it no longer blocks
    the car (OVERLAP_SQL only counts confirmed bookings), so others can book it."""
    r = get_reservation(db, reservation_id, user_id, now)
    if r is None:
        raise CannotCancel("Reservation not found.")
    reason = cancel_block_reason(r, now)
    if reason:
        raise CannotCancel(reason)
    db.execute("UPDATE reservations SET status = 'Cancelled' WHERE id = ? AND user_id = ?",
               (reservation_id, user_id))
    db.commit()


# ---------------------------------------------------------------------------
# Modify reservation (UI-06)
# ---------------------------------------------------------------------------
class CannotChange(Exception):
    pass


def change_block_reason(rental, now=None):
    """Why this booking's dates can't be changed right now, or None if they can.
    Same deadline as cancelling: up to 24 hours before pickup."""
    now = now or datetime.now()
    if rental["status"] == "Cancelled":
        return "This reservation is cancelled, so its dates can't be changed."
    if now >= cancel_deadline(rental["pickup_date"]):
        return "Dates can only be changed up to 24 hours before pickup."
    return None


def change_reservation_dates(db, reservation_id, user_id, pickup, ret, now=None):
    """UI-06: move the customer's own booking to new dates. It keeps the same car and the
    daily rate it was booked at; the total follows the new number of days. Chauffeur days that
    fall outside the new dates are removed (UI-08). Returns (new total, removed chauffeur days).

    The overlap check skips this booking itself, so the new dates may overlap the old ones.
    Check and update run in one locked transaction, like create_reservation."""
    db.execute("BEGIN IMMEDIATE")
    try:
        r = get_reservation(db, reservation_id, user_id, now)
        if r is None:
            raise CannotChange("Reservation not found.")
        reason = change_block_reason(r, now)
        if reason:
            raise CannotChange(reason)
        if (pickup, ret) == (r["pickup_date"], r["return_date"]):
            raise CannotChange("Those are the dates you already have. Pick different dates to change them.")
        status = db.execute("SELECT status FROM vehicles WHERE id = ?", (r["vehicle_id"],)).fetchone()[0]
        if status != "Available":
            raise CannotChange(f"The {r['vehicle']} is in maintenance, so this booking can't be moved. "
                               "You can cancel it and book another car.")
        if clashes(db, r["vehicle_id"], pickup, ret, reservation_id):
            raise CannotChange(f"The {r['vehicle']} is already booked for some of those days. "
                               "Try different dates.")
        days = (date.fromisoformat(ret) - date.fromisoformat(pickup)).days
        kept, dropped = split_driver_days(r["driver_days"], pickup, ret)
        db.execute("UPDATE reservations SET pickup_date = ?, return_date = ? WHERE id = ? AND user_id = ?",
                   (pickup, ret, reservation_id, user_id))
        total = save_driver_days(db, reservation_id, kept, r["daily_rate"] * days)
        db.commit()
        return total, dropped
    except Exception:
        db.rollback()
        raise


def clashes(db, vehicle_id, pickup, ret, ignore_id):
    """True if another confirmed booking (not `ignore_id`) has the car for any of those days."""
    return db.execute(
        OVERLAP_SQL.format(vid=":vid") + " AND r.id != :rid",
        {"vid": vehicle_id, "rid": ignore_id, "pickup_date": pickup, "return_date": ret},
    ).fetchone() is not None


# ---------------------------------------------------------------------------
# Staff reservation management (RES-01)
# ---------------------------------------------------------------------------
# Staff can see every booking and correct legitimate booking errors (Milestone 1,
# Fairness): change dates, move the booking to another car, or cancel it. Staff
# aren't bound by the customer's 24-hour rule, but they can't double-book a car.
STAFF_RES_STATUSES = ["Upcoming", "Active", "Completed", "Cancelled"]
MAX_RENTAL_DAYS = 60

STAFF_RES_SQL = """
    SELECT r.*, u.name AS customer, u.email, v.name AS vehicle, v.type, v.category,
           v.status AS vehicle_status,
           CAST(julianday(r.return_date) - julianday(r.pickup_date) AS INTEGER) AS days,
           datetime(r.created_at, 'localtime') AS booked_at
    FROM reservations r
    JOIN users u ON u.id = r.user_id
    JOIN vehicles v ON v.id = r.vehicle_id
"""


def _staff_row(row, today):
    r = dict(row, rental_status=rental_status(row, today))
    r["daily_rate"] = car_total(r) // r["days"] if r["days"] else 0
    return r


def staff_reservations(db, today, q="", status=""):
    """RES-01: every booking, newest pickup first. `q` matches the R-number, customer
    name or email, or the car's name or ID. Returns (rows, counts per status), where
    the counts cover the search but not the status filter, so each filter chip shows
    how many it would give."""
    sql, params = STAFF_RES_SQL, {}
    q = (q or "").strip()
    if q:
        number = q.upper().removeprefix("R-").removeprefix("R")
        sql += """ WHERE (CAST(r.id AS TEXT) = :num OR u.name LIKE :like OR u.email LIKE :like
                          OR v.name LIKE :like OR v.id LIKE :like)"""
        params = {"num": number, "like": f"%{q}%"}
    rows = [_staff_row(r, today) for r in db.execute(sql + " ORDER BY r.pickup_date DESC, r.id DESC", params)]
    counts = {s: sum(r["rental_status"] == s for r in rows) for s in STAFF_RES_STATUSES}
    if status in STAFF_RES_STATUSES:
        rows = [r for r in rows if r["rental_status"] == status]
    return rows, counts


def staff_get_reservation(db, reservation_id, today):
    row = db.execute(STAFF_RES_SQL + " WHERE r.id = ?", (reservation_id,)).fetchone()
    if row is None:
        return None
    return dict(_staff_row(row, today), driver_days=chauffeur_days_for(db, row["id"]))


def staff_fix_block_reason(r):
    """Why staff can't change this booking any more, or None if they can."""
    if r["rental_status"] == "Cancelled":
        return "This booking is cancelled."
    if r["rental_status"] == "Completed":
        return "This rental is already completed."
    return None


def staff_change_dates(db, reservation_id, pickup, ret, today):
    """Staff correct a booking's dates. Upcoming: any dates from today on. Active (car already
    collected): only the return date can change, e.g. an early return or an extension, and
    not to before today. Keeps the rate it was booked at. Chauffeur days outside the new dates
    are removed. Returns (old total, new total, removed chauffeur days)."""
    db.execute("BEGIN IMMEDIATE")
    try:
        r = staff_get_reservation(db, reservation_id, today)
        if r is None:
            raise CannotChange("Reservation not found.")
        reason = staff_fix_block_reason(r)
        if reason:
            raise CannotChange(reason)
        if (pickup, ret) == (r["pickup_date"], r["return_date"]):
            raise CannotChange("Those are the dates the booking already has.")
        if r["rental_status"] == "Active":
            if pickup != r["pickup_date"]:
                raise CannotChange("The car has already been collected, so only the return date can change.")
            if ret < today:
                raise CannotChange("The return date can't be before today.")
        elif pickup < today:
            raise CannotChange("Pickup date can't be in the past.")
        if ret <= pickup:
            raise CannotChange("Return date must be after the pickup date.")
        days = (date.fromisoformat(ret) - date.fromisoformat(pickup)).days
        if days > MAX_RENTAL_DAYS:
            raise CannotChange(f"Rentals can be at most {MAX_RENTAL_DAYS} days.")
        if clashes(db, r["vehicle_id"], pickup, ret, reservation_id):
            raise CannotChange(f"The {r['vehicle']} is already booked for some of those days. "
                               "Pick other dates, or move the booking to another car.")
        kept, dropped = split_driver_days(r["driver_days"], pickup, ret)
        db.execute("UPDATE reservations SET pickup_date = ?, return_date = ? WHERE id = ?",
                   (pickup, ret, reservation_id))
        total = save_driver_days(db, reservation_id, kept, r["daily_rate"] * days)
        db.commit()
        return r["total_price"], total, dropped
    except Exception:
        db.rollback()
        raise


def swap_options(db, r):
    """Other cars that are available and free for the whole booking, cheapest first."""
    return [v for v in search_available(db, r["pickup_date"], r["return_date"])
            if v["id"] != r["vehicle_id"]]


def staff_swap_vehicle(db, reservation_id, vehicle_id, today):
    """Move a booking to another car for the same dates, e.g. when its car goes into
    maintenance. The customer keeps the price they booked at. Returns the new car's name."""
    db.execute("BEGIN IMMEDIATE")
    try:
        r = staff_get_reservation(db, reservation_id, today)
        if r is None:
            raise CannotChange("Reservation not found.")
        reason = staff_fix_block_reason(r)
        if reason:
            raise CannotChange(reason)
        new = get_vehicle(db, vehicle_id)
        if new is None:
            raise CannotChange("Choose a car to move the booking to.")
        if new["id"] == r["vehicle_id"]:
            raise CannotChange("The booking is already on that car.")
        if not is_vehicle_available(db, new["id"], r["pickup_date"], r["return_date"]):
            raise CannotChange(f"The {new['name']} isn't free for those dates.")
        db.execute("UPDATE reservations SET vehicle_id = ? WHERE id = ?", (new["id"], reservation_id))
        db.commit()
        return new["name"]
    except Exception:
        db.rollback()
        raise


def staff_cancel(db, reservation_id, today):
    """Staff cancel an upcoming booking at any time (no 24-hour rule), e.g. a duplicate."""
    r = staff_get_reservation(db, reservation_id, today)
    if r is None:
        raise CannotChange("Reservation not found.")
    if r["rental_status"] != "Upcoming":
        raise CannotChange(staff_fix_block_reason(r)
                           or "The car has already been collected. Change the return date instead.")
    db.execute("UPDATE reservations SET status = 'Cancelled' WHERE id = ?", (reservation_id,))
    db.commit()


# ---------------------------------------------------------------------------
# Chauffeur service (UI-08)
# ---------------------------------------------------------------------------
# Customers can add a chauffeur to any day of a rental. The company has a fixed
# number of drivers, so like cars (FR-10) a day can't be booked past that limit.
CHAUFFEUR_RATE = 150      # $ per day
CHAUFFEUR_DRIVERS = 3     # drivers available each day


class DriverUnavailable(CannotChange):
    pass


def car_total(r):
    """What the booking costs for the car alone (total_price includes any chauffeur)."""
    return r["total_price"] - (r["chauffeur_total"] or 0)


def short_day(day):
    d = date.fromisoformat(day)
    return f"{d:%a %b} {d.day}"


def rental_days(pickup, ret):
    """The days the customer has the car, which are the days they pay for: pickup up to
    (not including) the return day."""
    start = date.fromisoformat(pickup)
    return [(start + timedelta(days=i)).isoformat()
            for i in range((date.fromisoformat(ret) - start).days)]


def chauffeur_days_for(db, reservation_id):
    return [row[0] for row in db.execute(
        "SELECT day FROM chauffeur_days WHERE reservation_id = ? ORDER BY day", (reservation_id,))]


def drivers_booked(db, day, ignore_id=None):
    """How many drivers confirmed bookings already have on `day` (not counting `ignore_id`)."""
    return db.execute(
        """SELECT COUNT(*) FROM chauffeur_days c JOIN reservations r ON r.id = c.reservation_id
           WHERE r.status = 'Confirmed' AND c.day = ? AND r.id != ?""",
        (day, ignore_id or -1),
    ).fetchone()[0]


def driver_options(db, pickup, ret, ignore_id=None, chosen=()):
    """One entry per rental day: how many drivers are still free, and whether it's chosen."""
    return [{"day": day, "label": short_day(day), "chosen": day in chosen,
             "free": max(CHAUFFEUR_DRIVERS - drivers_booked(db, day, ignore_id), 0)}
            for day in rental_days(pickup, ret)]


def check_driver_days(db, days, pickup, ret, ignore_id):
    """Raise DriverUnavailable unless every day is a rental day with a driver free."""
    allowed = set(rental_days(pickup, ret))
    for day in days:
        if day not in allowed:
            raise DriverUnavailable("A chauffeur can only be booked on the days you have the car.")
    for day in days:
        if drivers_booked(db, day, ignore_id) >= CHAUFFEUR_DRIVERS:
            raise DriverUnavailable(f"No chauffeurs are free on {short_day(day)}. "
                                    "Pick other days, or book without a chauffeur.")


def split_driver_days(days, pickup, ret):
    """(kept, dropped): chauffeur days still inside new rental dates, and those that aren't."""
    inside = set(rental_days(pickup, ret))
    return [d for d in days if d in inside], [d for d in days if d not in inside]


def save_driver_days(db, reservation_id, days, car_cost):
    """Replace the booking's chauffeur days and update its totals. Returns the new total.
    The caller checks the days and commits."""
    db.execute("DELETE FROM chauffeur_days WHERE reservation_id = ?", (reservation_id,))
    db.executemany("INSERT INTO chauffeur_days (reservation_id, day) VALUES (?, ?)",
                   [(reservation_id, day) for day in days])
    chauffeur = CHAUFFEUR_RATE * len(days)
    db.execute("UPDATE reservations SET chauffeur_total = ?, total_price = ? WHERE id = ?",
               (chauffeur, car_cost + chauffeur, reservation_id))
    return car_cost + chauffeur


def set_chauffeur_days(db, reservation_id, user_id, days, now=None):
    """UI-08: the customer adds or removes chauffeur days on their own booking, up to
    24 hours before pickup (the same rule as changing dates). Returns (old total, new total)."""
    days = sorted(set(days))
    db.execute("BEGIN IMMEDIATE")
    try:
        r = get_reservation(db, reservation_id, user_id, now)
        if r is None:
            raise CannotChange("Reservation not found.")
        if r["status"] == "Cancelled":
            raise CannotChange("This reservation is cancelled.")
        if not r["can_change"]:
            raise CannotChange("A chauffeur can only be added or removed up to 24 hours before pickup.")
        if days == r["driver_days"]:
            raise CannotChange("No changes to save.")
        check_driver_days(db, days, r["pickup_date"], r["return_date"], reservation_id)
        total = save_driver_days(db, reservation_id, days, car_total(r))
        db.commit()
        return r["total_price"], total
    except Exception:
        db.rollback()
        raise


def staff_set_chauffeur_days(db, reservation_id, days, today):
    """Staff fix a booking's chauffeur days (no 24-hour rule). Days that have already
    passed stay as they are. Returns (old total, new total)."""
    db.execute("BEGIN IMMEDIATE")
    try:
        r = staff_get_reservation(db, reservation_id, today)
        if r is None:
            raise CannotChange("Reservation not found.")
        reason = staff_fix_block_reason(r)
        if reason:
            raise CannotChange(reason)
        past = {d for d in r["driver_days"] if d < today}
        if any(d < today and d not in past for d in days):
            raise CannotChange("A chauffeur can't be added to a day that has already passed.")
        days = sorted(past | {d for d in days if d >= today})
        if days == r["driver_days"]:
            raise CannotChange("No changes to save.")
        check_driver_days(db, days, r["pickup_date"], r["return_date"], reservation_id)
        total = save_driver_days(db, reservation_id, days, car_total(r))
        db.commit()
        return r["total_price"], total
    except Exception:
        db.rollback()
        raise


# ---------------------------------------------------------------------------
# Profile & account (UI-07)
# ---------------------------------------------------------------------------
MIN_PASSWORD_LENGTH = 8   # same rule as sign-up
MAX_NAME_LENGTH = 60


def valid_email(email):
    """Same check as sign-up: something@something.something"""
    return "@" in email and "." in email.split("@")[-1] and " " not in email


def validate_profile(db, form, user_id):
    """Check the name and email a customer typed. Returns (data, errors), where
    errors maps a field name to its message (empty when everything is fine)."""
    data = {"name": (form.get("name") or "").strip(),
            "email": (form.get("email") or "").strip().lower()}
    errors = {}
    if not data["name"]:
        errors["name"] = "Enter your name."
    elif len(data["name"]) > MAX_NAME_LENGTH:
        errors["name"] = f"Name must be under {MAX_NAME_LENGTH} characters."
    if not data["email"]:
        errors["email"] = "Enter your email address."
    elif not valid_email(data["email"]):
        errors["email"] = "Enter a valid email address, like name@example.com."
    elif db.execute("SELECT 1 FROM users WHERE email = ? AND id != ?",
                    (data["email"], user_id)).fetchone():
        errors["email"] = "Another account already uses that email."
    return data, errors


def update_profile(db, user_id, name, email):
    db.execute("UPDATE users SET name = ?, email = ? WHERE id = ?", (name, email, user_id))
    db.commit()


def change_password(db, user_id, form):
    """Change the password if the current one is right and the new one is valid.
    Returns a dict of field errors; empty means the password was changed."""
    current = form.get("current_password") or ""
    new = form.get("new_password") or ""
    confirm = form.get("confirm_password") or ""
    row = db.execute("SELECT password_hash FROM users WHERE id = ?", (user_id,)).fetchone()
    errors = {}
    if not current:
        errors["current_password"] = "Enter your current password."
    elif not check_password_hash(row["password_hash"], current):
        errors["current_password"] = "That isn't your current password."
    if len(new) < MIN_PASSWORD_LENGTH:
        errors["new_password"] = f"New password must be at least {MIN_PASSWORD_LENGTH} characters."
    elif new == current:
        errors["new_password"] = "New password must be different from your current one."
    elif confirm != new:
        errors["confirm_password"] = "The two new passwords don't match."
    if not errors:
        db.execute("UPDATE users SET password_hash = ? WHERE id = ?",
                   (generate_password_hash(new), user_id))
        db.commit()
    return errors


def account_summary(db, user_id, today):
    """Booking counts and total spent, shown on the profile page."""
    row = db.execute(
        """
        SELECT COUNT(*) AS bookings,
               COALESCE(SUM(pickup_date > :today), 0) AS upcoming,
               COALESCE(SUM(return_date < :today), 0) AS completed,
               COALESCE(SUM(total_price), 0) AS spent
        FROM reservations WHERE user_id = :uid AND status = 'Confirmed'
        """,
        {"uid": user_id, "today": today},
    ).fetchone()
    return dict(row)


# ---------------------------------------------------------------------------
# Manage vehicles (VEH-01, FR-6)
# ---------------------------------------------------------------------------
TRANSMISSIONS = ["Automatic", "Manual"]
FUEL_TYPES = ["Petrol", "Diesel", "Hybrid", "Electric"]
VEHICLE_STATUSES = ["Available", "Maintenance"]

# form field -> (label, min, max) for the whole-number fields
VEHICLE_NUMBERS = {
    "price_per_day": ("Price per day", 1, 2000),
    "seats": ("Seats", 1, 15),
    "mileage_km": ("Mileage", 0, 1_000_000),
}


def list_vehicles(db, q=None, vtype=None, category=None, status=None):
    """VEH-01: the whole fleet, optionally searched by name/ID/type and filtered."""
    sql = "SELECT * FROM vehicles WHERE 1 = 1"
    params = {}
    if q:
        sql += " AND (name LIKE :q OR id LIKE :q OR type LIKE :q)"
        params["q"] = f"%{q}%"
    for column, value in (("type", vtype), ("category", category), ("status", status)):
        if value:
            sql += f" AND {column} = :{column}"
            params[column] = value
    return db.execute(sql + " ORDER BY id", params).fetchall()


def get_vehicle(db, vehicle_id):
    return db.execute("SELECT * FROM vehicles WHERE id = ?", (vehicle_id,)).fetchone()


def validate_vehicle(form, new=True):
    """Check an add/edit form. Returns (clean values, {field: error message}).
    Mileage is only set when a car is added; after that it grows as returns are logged (REP-02)."""
    data, errors = {}, {}
    name = (form.get("name") or "").strip()
    if not name:
        errors["name"] = "Enter the vehicle name."
    elif len(name) > 60:
        errors["name"] = "Keep the name under 60 characters."
    data["name"] = name
    for field, label, choices in (("type", "Type", TYPES), ("category", "Category", CATEGORIES),
                                  ("transmission", "Transmission", TRANSMISSIONS),
                                  ("fuel_type", "Fuel type", FUEL_TYPES),
                                  ("status", "Availability", VEHICLE_STATUSES)):
        data[field] = form.get(field) or ""
        if data[field] not in choices:
            article = "an" if label[0] in "AEIOU" else "a"
            errors[field] = f"Choose {article} {label.lower()}."
    for field, (label, low, high) in VEHICLE_NUMBERS.items():
        if field == "mileage_km" and not new:
            continue
        raw = (form.get(field) or "").strip()
        data[field] = raw
        try:
            value = int(raw)
        except ValueError:
            errors[field] = f"{label} must be a whole number."
            continue
        if not low <= value <= high:
            errors[field] = f"{label} must be between {low:,} and {high:,}."
        else:
            data[field] = value
    return data, errors


def next_vehicle_id(db):
    row = db.execute("SELECT MAX(CAST(SUBSTR(id, 2) AS INTEGER)) FROM vehicles WHERE id LIKE 'V%'").fetchone()
    return f"V{(row[0] or 0) + 1:03d}"


def add_vehicle(db, data):
    """Add a car to the fleet. A new car counts as just serviced."""
    vehicle_id = next_vehicle_id(db)
    db.execute(
        """INSERT INTO vehicles (id, name, type, category, price_per_day, seats, transmission,
                                 fuel_type, mileage_km, status, last_service_km)
           VALUES (:id, :name, :type, :category, :price_per_day, :seats, :transmission,
                   :fuel_type, :mileage_km, :status, :mileage_km)""",
        dict(data, id=vehicle_id),
    )
    db.commit()
    return vehicle_id


def update_vehicle(db, vehicle_id, data):
    """Edit a car's details. Existing bookings keep the price they were booked at."""
    db.execute(
        """UPDATE vehicles SET name = :name, type = :type, category = :category,
                  price_per_day = :price_per_day, seats = :seats, transmission = :transmission,
                  fuel_type = :fuel_type, status = :status
           WHERE id = :id""",
        dict(data, id=vehicle_id),
    )
    db.commit()


def upcoming_bookings(db, vehicle_id, today):
    """Confirmed bookings for this car that haven't finished yet."""
    return db.execute(
        "SELECT COUNT(*) FROM reservations WHERE vehicle_id = ? AND status = 'Confirmed'"
        " AND return_date > ?", (vehicle_id, today)).fetchone()[0]


def set_vehicle_status(db, vehicle_id, status):
    """Available cars show in search; Maintenance cars are hidden and can't be booked."""
    if status not in VEHICLE_STATUSES:
        raise ValueError(status)
    cur = db.execute("UPDATE vehicles SET status = ? WHERE id = ?", (status, vehicle_id))
    db.commit()
    return cur.rowcount == 1


# ---------------------------------------------------------------------------
# Daily rental report (REP-01)
# ---------------------------------------------------------------------------
def day_status(rental, day):
    """What happens with this rental on `day`: picked up, returned, or out all day."""
    if rental["pickup_date"] == day:
        return "Pickup"
    if rental["return_date"] == day:
        return "Return"
    return "On rent"


def daily_rentals(db, day):
    """Every confirmed rental where the car is out (or being picked up) on `day`."""
    return db.execute(
        """
        SELECT r.*, u.name AS customer, v.name AS vehicle,
               EXISTS (SELECT 1 FROM chauffeur_days c
                       WHERE c.reservation_id = r.id AND c.day = :day) AS with_driver
        FROM reservations r
        JOIN users u ON u.id = r.user_id
        JOIN vehicles v ON v.id = r.vehicle_id
        WHERE r.status = 'Confirmed'
          AND r.pickup_date <= :day AND r.return_date >= :day
        ORDER BY r.pickup_date, r.id
        """,
        {"day": day},
    ).fetchall()


def recent_reservations(db, limit=8):
    """Newest bookings first, so staff see a reservation as soon as it's made."""
    return db.execute(
        """
        SELECT r.*, u.name AS customer, v.name AS vehicle,
               CAST(julianday(r.return_date) - julianday(r.pickup_date) AS INTEGER) AS days,
               datetime(r.created_at, 'localtime') AS booked_at,
               (SELECT COUNT(*) FROM chauffeur_days c WHERE c.reservation_id = r.id) AS driver_days
        FROM reservations r
        JOIN users u ON u.id = r.user_id
        JOIN vehicles v ON v.id = r.vehicle_id
        WHERE r.status = 'Confirmed'
        ORDER BY r.id DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()


# ---------------------------------------------------------------------------
# Vehicle utilization report (REP-02)
# ---------------------------------------------------------------------------
REPORT_PERIODS = [7, 30, 90]          # "last N days" options, including today
SERVICE_INTERVAL_KM = 10000           # service every 10,000 km
SERVICE_SOON_KM = 8000                # warn 2,000 km ahead
MAX_KM_PER_RENTAL = 20000


class InvalidReturn(Exception):
    pass


def maintenance_status(vehicle):
    if vehicle["status"] == "Maintenance":
        return "In maintenance"
    since = vehicle["mileage_km"] - vehicle["last_service_km"]
    if since >= SERVICE_INTERVAL_KM:
        return "Service due"
    if since >= SERVICE_SOON_KM:
        return "Service soon"
    return "OK"


def report_period(days, today):
    """(start, end) ISO dates for the last `days` days including today; end is exclusive."""
    return (today - timedelta(days=days - 1)).isoformat(), (today + timedelta(days=1)).isoformat()


def utilization_report(db, start, end):
    """REP-02: usage and maintenance for every vehicle between start and end (exclusive).

    Days rented counts only the part of each rental inside the period, so utilization
    is days rented / days in period. Km driven counts rentals returned in the period."""
    period_days = (date.fromisoformat(end) - date.fromisoformat(start)).days
    rows = db.execute(
        """
        SELECT v.*,
               COUNT(r.id) AS rentals,
               CAST(COALESCE(SUM(julianday(MIN(r.return_date, :end))
                                 - julianday(MAX(r.pickup_date, :start))), 0) AS INTEGER) AS days_rented,
               (SELECT COALESCE(SUM(k.km_driven), 0) FROM reservations k
                WHERE k.vehicle_id = v.id AND k.status = 'Confirmed'
                  AND k.return_date >= :start AND k.return_date < :end) AS km_driven
        FROM vehicles v
        LEFT JOIN reservations r
               ON r.vehicle_id = v.id AND r.status = 'Confirmed'
              AND r.pickup_date < :end AND r.return_date > :start
        GROUP BY v.id
        """,
        {"start": start, "end": end},
    ).fetchall()
    vehicles = [dict(v,
                     utilization=v["days_rented"] / period_days,
                     km_since_service=v["mileage_km"] - v["last_service_km"],
                     maintenance=maintenance_status(v)) for v in rows]
    vehicles.sort(key=lambda v: (-v["utilization"], -v["rentals"], v["id"]))

    by_type = []
    for t in TYPES:
        group = [v for v in vehicles if v["type"] == t]
        if group:
            days = sum(v["days_rented"] for v in group)
            by_type.append({"type": t, "vehicles": len(group),
                            "rentals": sum(v["rentals"] for v in group),
                            "days_rented": days,
                            "km_driven": sum(v["km_driven"] for v in group),
                            "utilization": days / (len(group) * period_days)})

    total_days = sum(v["days_rented"] for v in vehicles)
    summary = {
        "period_days": period_days,
        "utilization": total_days / (len(vehicles) * period_days) if vehicles else 0,
        "rentals": sum(v["rentals"] for v in vehicles),
        "km_driven": sum(v["km_driven"] for v in vehicles),
        "service_due": sum(v["maintenance"] == "Service due" for v in vehicles),
        "top": vehicles[0] if vehicles and vehicles[0]["days_rented"] else None,
    }
    return vehicles, by_type, summary


def returns_to_log(db, today):
    """Rentals that have ended but whose km driven hasn't been recorded yet."""
    return db.execute(
        """
        SELECT r.*, u.name AS customer, v.name AS vehicle, v.mileage_km
        FROM reservations r
        JOIN users u ON u.id = r.user_id
        JOIN vehicles v ON v.id = r.vehicle_id
        WHERE r.status = 'Confirmed' AND r.return_date <= ? AND r.km_driven IS NULL
        ORDER BY r.return_date, r.id
        """,
        (today,),
    ).fetchall()


def record_return(db, reservation_id, km, today):
    """Log the km driven on a finished rental and add it to the car's odometer."""
    if km is None or not 0 <= km <= MAX_KM_PER_RENTAL:
        raise InvalidReturn(f"Enter the km driven as a whole number from 0 to {MAX_KM_PER_RENTAL:,}.")
    db.execute("BEGIN IMMEDIATE")
    try:
        r = db.execute("SELECT * FROM reservations WHERE id = ?", (reservation_id,)).fetchone()
        if r is None or r["status"] != "Confirmed" or r["return_date"] > today:
            raise InvalidReturn("Only finished rentals can be logged.")
        if r["km_driven"] is not None:
            raise InvalidReturn("The km for this rental have already been logged.")
        db.execute("UPDATE reservations SET km_driven = ? WHERE id = ?", (km, reservation_id))
        db.execute("UPDATE vehicles SET mileage_km = mileage_km + ? WHERE id = ?",
                   (km, r["vehicle_id"]))
        db.commit()
    except Exception:
        db.rollback()
        raise


def mark_serviced(db, vehicle_id):
    """Reset the service counter: the car was serviced at its current odometer reading.
    A car that was in Maintenance is done and goes back to Available.
    Returns the car's status before the service, or None if there's no such car."""
    row = db.execute("SELECT status FROM vehicles WHERE id = ?", (vehicle_id,)).fetchone()
    if row is None:
        return None
    db.execute("UPDATE vehicles SET last_service_km = mileage_km, status = 'Available' WHERE id = ?",
               (vehicle_id,))
    db.commit()
    return row["status"]


# ---------------------------------------------------------------------------
# Customer preference report (REP-03, FR-9)
# ---------------------------------------------------------------------------
# A booking counts toward the period its pickup date falls in. Cancelled
# bookings don't count as a preference, but the cancellation rate is shown.
RENTAL_LENGTHS = [("1–2 days", 1, 2), ("3–4 days", 3, 4), ("5–7 days", 5, 7), ("8+ days", 8, None)]


def _popularity(bookings, key, names, by_popularity=True):
    """Bookings, share, rental days and revenue for each name in `names`, most booked first
    (or in the order given, when by_popularity is False).
    Names nobody booked stay in the list with 0, so staff can see what isn't popular."""
    total = len(bookings)
    rows = []
    for name in names:
        group = [b for b in bookings if key(b) == name]
        days = sum(b["days"] for b in group)
        rows.append({"name": name, "bookings": len(group),
                     "share": len(group) / total if total else 0,
                     "days": days, "avg_days": days / len(group) if group else 0,
                     "revenue": sum(b["total_price"] for b in group)})
    order = {n: i for i, n in enumerate(names)}
    if by_popularity:
        rows.sort(key=lambda r: (-r["bookings"], -r["days"], order[r["name"]]))
    return rows


def _favourite(group, field):
    """The value a customer booked most often. Ties go to more rental days, then to
    whichever they booked most recently."""
    counts = {}
    for b in group:
        n, d, _ = counts.get(b[field], (0, 0, ""))
        counts[b[field]] = (n + 1, d + b["days"], b["pickup_date"])
    return max(counts, key=lambda k: counts[k])


def _length_label(days):
    for label, low, high in RENTAL_LENGTHS:
        if days >= low and (high is None or days <= high):
            return label


def preference_report(db, start, end):
    """REP-03: what customers book between start and end (exclusive, by pickup date)."""
    rows = db.execute(
        """
        SELECT r.id, r.user_id, u.name AS customer, r.vehicle_id, v.name AS vehicle,
               v.type, v.category, r.pickup_date, r.total_price, r.status, r.chauffeur_total,
               (SELECT COUNT(*) FROM chauffeur_days c WHERE c.reservation_id = r.id) AS driver_days,
               CAST(julianday(r.return_date) - julianday(r.pickup_date) AS INTEGER) AS days
        FROM reservations r
        JOIN users u ON u.id = r.user_id
        JOIN vehicles v ON v.id = r.vehicle_id
        WHERE r.pickup_date >= ? AND r.pickup_date < ?
        ORDER BY r.pickup_date, r.id
        """,
        (start, end),
    ).fetchall()
    bookings = [dict(r) for r in rows if r["status"] == "Confirmed"]
    cancelled = len(rows) - len(bookings)

    fleet = db.execute("SELECT id, name, type, category FROM vehicles ORDER BY id").fetchall()
    info = {v["id"]: v for v in fleet}
    vehicles = _popularity(bookings, lambda b: b["vehicle_id"], [v["id"] for v in fleet])
    for v in vehicles:
        v.update(id=v["name"], name=info[v["name"]]["name"],
                 type=info[v["name"]]["type"], category=info[v["name"]]["category"])

    customers = []
    for uid in {b["user_id"] for b in bookings}:
        group = [b for b in bookings if b["user_id"] == uid]
        customers.append({"name": group[0]["customer"], "bookings": len(group),
                          "days": sum(b["days"] for b in group),
                          "spent": sum(b["total_price"] for b in group),
                          "fav_type": _favourite(group, "type"),
                          "fav_category": _favourite(group, "category")})
    customers.sort(key=lambda c: (-c["bookings"], -c["spent"], c["name"]))

    # Bookings over time: one bar per day for short periods, per week for long ones.
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    step = 1 if (last - first).days <= 31 else 7
    trend, day = [], first
    while day < last:
        nxt = min(day + timedelta(days=step), last)
        trend.append({"start": day, "end": nxt - timedelta(days=1),
                      "bookings": sum(day.isoformat() <= b["pickup_date"] < nxt.isoformat()
                                      for b in bookings)})
        day = nxt

    n = len(bookings)
    summary = {
        "bookings": n,
        "customers": len(customers),
        "avg_days": sum(b["days"] for b in bookings) / n if n else 0,
        "avg_value": sum(b["total_price"] for b in bookings) / n if n else 0,
        "repeat_rate": (sum(c["bookings"] > 1 for c in customers) / len(customers)
                        if customers else 0),
        "cancelled": cancelled,
        "cancel_rate": cancelled / len(rows) if rows else 0,
        # UI-08: how many bookings add a chauffeur
        "with_driver": sum(b["driver_days"] > 0 for b in bookings),
        "driver_rate": sum(b["driver_days"] > 0 for b in bookings) / n if n else 0,
        "driver_days": sum(b["driver_days"] for b in bookings),
        "chauffeur_revenue": sum(b["chauffeur_total"] for b in bookings),
    }
    report = {
        "summary": summary,
        "vehicles": vehicles,
        "types": _popularity(bookings, lambda b: b["type"], TYPES),
        "categories": _popularity(bookings, lambda b: b["category"], CATEGORIES),
        "lengths": _popularity(bookings, lambda b: _length_label(b["days"]),
                               [label for label, _, _ in RENTAL_LENGTHS], by_popularity=False),
        "customers": customers,
        "trend": trend,
        "trend_step": step,
    }
    for key in ("vehicles", "types", "categories"):
        top = report[key][0] if report[key] and report[key][0]["bookings"] else None
        summary["top_" + key] = top
    return report


def preference_csv(report):
    """The report as CSV text for Excel: one row per vehicle, type, category,
    rental length and customer, with a Section column saying which is which."""
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Section", "Name", "Type", "Category", "Bookings", "Share (%)",
                "Rental days", "Revenue ($)", "Favourite type", "Favourite category"])
    for v in report["vehicles"]:
        w.writerow(["Vehicle", f'{v["id"]} {v["name"]}', v["type"], v["category"], v["bookings"],
                    round(v["share"] * 100, 1), v["days"], v["revenue"], "", ""])
    for section, key in (("Type", "types"), ("Category", "categories"), ("Rental length", "lengths")):
        for r in report[key]:
            w.writerow([section, r["name"], "", "", r["bookings"], round(r["share"] * 100, 1),
                        r["days"], r["revenue"], "", ""])
    s = report["summary"]
    w.writerow(["Chauffeur", "Bookings with a chauffeur", "", "", s["with_driver"],
                round(s["driver_rate"] * 100, 1), s["driver_days"], s["chauffeur_revenue"], "", ""])
    total = report["summary"]["bookings"]
    for c in report["customers"]:
        w.writerow(["Customer", c["name"], "", "", c["bookings"],
                    round(c["bookings"] / total * 100, 1) if total else 0,
                    c["days"], c["spent"], c["fav_type"], c["fav_category"]])
    return out.getvalue()


def fleet_stats(db, day):
    total = db.execute("SELECT COUNT(*) FROM vehicles").fetchone()[0]
    maintenance = db.execute(
        "SELECT COUNT(*) FROM vehicles WHERE status = 'Maintenance'"
    ).fetchone()[0]
    rented = db.execute(
        """SELECT COUNT(DISTINCT vehicle_id) FROM reservations
           WHERE status = 'Confirmed' AND pickup_date <= :d AND return_date > :d""",
        {"d": day},
    ).fetchone()[0]
    pickups = db.execute(
        "SELECT COUNT(*) FROM reservations WHERE status = 'Confirmed' AND pickup_date = ?",
        (day,),
    ).fetchone()[0]
    return {
        "total": total,
        "maintenance": maintenance,
        "rented": rented,
        "available": total - maintenance - rented,
        "pickups": pickups,
        "drivers": drivers_booked(db, day),          # UI-08
        "driver_capacity": CHAUFFEUR_DRIVERS,
    }
