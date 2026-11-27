"""Sprint 1 unit/integration tests. Run with:  python -m pytest -v

Each test is tagged with the backlog story whose acceptance criteria it checks.
"""
import os
import re
import sqlite3
import sys
from datetime import date, datetime, time, timedelta

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import db as store  # noqa: E402
from app import create_app  # noqa: E402

D = lambda n: (date.today() + timedelta(days=n)).isoformat()  # noqa: E731


@pytest.fixture
def app(tmp_path):
    return create_app({"TESTING": True, "DATABASE": str(tmp_path / "test.db")})


@pytest.fixture
def client(app):
    return app.test_client()


def csrf(client):
    """Load the login page to get a session CSRF token."""
    html = client.get("/login").get_data(as_text=True)
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def daily_report(html):
    """Just the daily report part of the dashboard (above Recent bookings)."""
    return html.split("Recent bookings")[0]


def login(client, email="customer@example.com", password="password123", role="customer"):
    return client.post("/login", data={"email": email, "password": password, "role": role,
                                       "csrf_token": csrf(client)})


# ----------------------------------------------------------------- AUTH / security
def test_customer_login_success(client):
    r = login(client)
    assert r.status_code == 302 and r.headers["Location"].endswith("/")
    assert client.get("/home").status_code == 200


def test_wrong_password_rejected(client):
    r = login(client, password="nope")
    assert r.status_code == 401
    assert b"Incorrect email or password" in r.data


def test_customer_cannot_log_in_as_staff(client):
    r = login(client, role="staff")
    assert r.status_code == 401
    assert b"can&#39;t sign in as an employee" in r.data


def test_staff_login_goes_to_dashboard(client):
    login(client, "staff@example.com", "staff123", "staff")
    r = client.get("/")
    assert r.headers["Location"].endswith("/staff/dashboard")


def test_signup_creates_customer(client, app):
    r = client.post("/signup", data={"name": "New Person", "email": "new@example.com",
                                     "password": "longenough", "csrf_token": csrf(client)})
    assert r.status_code == 302
    with app.app_context():
        u = store.get_db().execute("SELECT role FROM users WHERE email='new@example.com'").fetchone()
    assert u["role"] == "customer"


def test_signup_duplicate_email_and_short_password(client):
    t = csrf(client)
    r = client.post("/signup", data={"name": "X", "email": "customer@example.com",
                                     "password": "longenough", "csrf_token": t})
    assert b"already exists" in r.data
    r = client.post("/signup", data={"name": "X", "email": "x@example.com",
                                     "password": "short", "csrf_token": t})
    assert b"at least 8 characters" in r.data


def test_pages_require_login(client):
    for url in ["/home", "/vehicles/V001", "/staff/dashboard"]:
        assert client.get(url).status_code == 302


def test_role_based_access(client):
    login(client)  # customer
    assert client.get("/staff/dashboard").status_code == 403


def test_staff_cannot_use_customer_pages(client):
    login(client, "staff@example.com", "staff123", "staff")
    assert client.get("/home").status_code == 403


def test_post_without_csrf_token_rejected(client):
    r = client.post("/login", data={"email": "customer@example.com", "password": "password123"})
    assert r.status_code == 400


def test_passwords_are_hashed(app):
    with app.app_context():
        h = store.get_db().execute("SELECT password_hash FROM users LIMIT 1").fetchone()[0]
    assert "password123" not in h


# ----------------------------------------------------------------- UI-01 search
def test_search_by_type_and_category(client):
    login(client)
    html = client.get(f"/home?pickup={D(20)}&return={D(23)}&type=SUV&category=Standard").get_data(as_text=True)
    assert "Honda CR-V" in html and "Toyota RAV4" in html and "Kia Sportage" in html
    assert "Toyota Camry" not in html       # Sedan
    assert "Ford Explorer" not in html      # Premium


def test_search_hides_maintenance_vehicles(client):
    login(client)
    html = client.get(f"/home?pickup={D(20)}&return={D(23)}&type=Hatchback").get_data(as_text=True)
    assert "Volkswagen Golf" not in html    # in maintenance
    assert "Mazda3 Sport" in html


def test_search_hides_vehicles_booked_for_those_dates(client):
    login(client)
    # Seed data: V002 Honda CR-V is booked from day 5 to day 9.
    html = client.get(f"/home?pickup={D(6)}&return={D(8)}&type=SUV").get_data(as_text=True)
    assert "Honda CR-V" not in html
    html = client.get(f"/home?pickup={D(20)}&return={D(22)}&type=SUV").get_data(as_text=True)
    assert "Honda CR-V" in html


def test_search_rejects_bad_dates(client):
    login(client)
    assert b"must be after the pickup" in client.get(f"/home?pickup={D(5)}&return={D(3)}").data
    assert b"can&#39;t be in the past" in client.get(f"/home?pickup={D(-2)}&return={D(3)}").data


# ----------------------------------------------------------------- UI-02 details
def test_view_details_shows_specs_and_total(client):
    login(client)
    html = client.get(f"/vehicles/V001?pickup={D(20)}&return={D(23)}").get_data(as_text=True)
    for text in ["Toyota Camry", "Sedan", "Economy", "Automatic", "Petrol", "28,000 km", "$135"]:
        assert text in html
    assert "Reserve This Vehicle" in html


def test_details_asks_for_rental_days(client):
    login(client)
    html = client.get("/vehicles/V007").get_data(as_text=True)  # no dates chosen yet
    assert "When do you need it?" in html
    assert 'name="pickup"' in html and 'name="return"' in html
    assert f'value="{D(1)}"' in html and f'value="{D(4)}"' in html  # sensible defaults
    assert "Reserve This Vehicle" in html


def test_details_changing_days_updates_total(client):
    login(client)
    html = client.get(f"/vehicles/V001?pickup={D(20)}&return={D(25)}").get_data(as_text=True)
    assert "5 days" in html and "$225" in html  # 5 x $45
    assert f'name="pickup" value="{D(20)}"' in html  # reserve form books these exact days


def test_details_bad_days_show_error_and_no_reserve(client):
    login(client)
    html = client.get(f"/vehicles/V001?pickup={D(10)}&return={D(8)}").get_data(as_text=True)
    assert "must be after the pickup" in html
    assert "Reserve This Vehicle" not in html


def test_details_unknown_vehicle_404(client):
    login(client)
    assert client.get("/vehicles/V999").status_code == 404


# ----------------------------------------------------------------- UI-03 reserve + FR-10
def reserve(client, vid, p, r):
    return client.post(f"/vehicles/{vid}/reserve",
                       data={"pickup": p, "return": r, "csrf_token": csrf(client)})


def test_reserve_creates_booking_and_confirmation(client, app):
    login(client)
    r = reserve(client, "V004", D(30), D(33))
    assert r.status_code == 302 and "/reservations/" in r.headers["Location"]
    page = client.get(r.headers["Location"]).get_data(as_text=True)
    assert "Reservation confirmed" in page and "$360" in page  # 3 days x $120


def test_double_booking_is_blocked(client, app):
    login(client)
    reserve(client, "V004", D(30), D(33))
    r = reserve(client, "V004", D(31), D(35))          # overlaps
    assert "/reservations/" not in r.headers["Location"]
    with app.app_context():
        n = store.get_db().execute("SELECT COUNT(*) FROM reservations WHERE vehicle_id='V004'"
                                   " AND pickup_date >= ?", (D(30),)).fetchone()[0]
    assert n == 1


def test_back_to_back_booking_allowed(client):
    login(client)
    reserve(client, "V004", D(30), D(33))
    r = reserve(client, "V004", D(33), D(35))          # pickup on previous return day
    assert "/reservations/" in r.headers["Location"]


def test_cannot_reserve_maintenance_vehicle(client):
    login(client)
    r = reserve(client, "V006", D(30), D(33))
    assert "/reservations/" not in r.headers["Location"]


def test_customer_cannot_view_someone_elses_reservation(client, app):
    with app.app_context():
        saras = store.get_db().execute(
            "SELECT id FROM reservations WHERE user_id = 3 LIMIT 1").fetchone()[0]
    login(client)  # Jane (user 1)
    assert client.get(f"/reservations/{saras}").status_code == 404


@pytest.mark.parametrize("pickup,ret,expected", [
    (5, 9, False),   # exact same dates as existing booking
    (4, 6, False),   # overlaps start
    (8, 12, False),  # overlaps end
    (6, 7, False),   # inside
    (3, 10, False),  # surrounds
    (1, 5, True),    # ends on existing pickup day
    (9, 12, True),   # starts on existing return day
])
def test_availability_overlap_rules(app, pickup, ret, expected):
    # Seed: V002 booked from day 5 to day 9
    with app.app_context():
        assert store.is_vehicle_available(store.get_db(), "V002", D(pickup), D(ret)) is expected


# ----------------------------------------------------------------- UI-04 rental history
def history_rows(html):
    """Just the table body of the history page."""
    return html.split("<tbody>")[1].split("</tbody>")[0] if "<tbody>" in html else ""


def test_history_shows_past_and_current_rentals(client):
    login(client)  # Jane
    html = client.get("/history").get_data(as_text=True)
    rows = history_rows(html)
    # Seed: BMW (completed), RAV4 (completed), Elantra (cancelled), Camry (active today)
    for text in ["BMW 3 Series", "Toyota RAV4", "Hyundai Elantra", "Toyota Camry",
                 D(-40), D(-37), "$360", "3 days"]:
        assert text in rows
    assert rows.count("Completed") == 2 and rows.count("Cancelled") == 1 and rows.count("Active") == 1
    assert "Showing 4 of 4 records" in html


def test_history_hides_upcoming_bookings(client):
    login(client)
    rows = history_rows(client.get("/history").get_data(as_text=True))
    assert "Honda CR-V" not in rows  # Jane's CR-V booking starts in 5 days


def test_history_cancelled_has_no_charge(client):
    login(client)
    rows = history_rows(client.get("/history?status=Cancelled").get_data(as_text=True))
    assert "Hyundai Elantra" in rows and "No charge" in rows and "$" not in rows


@pytest.mark.parametrize("status,shown,hidden", [
    ("Completed", ["BMW 3 Series", "Toyota RAV4"], ["Hyundai Elantra", "Toyota Camry"]),
    ("Cancelled", ["Hyundai Elantra"], ["BMW 3 Series", "Toyota Camry"]),
    ("Active", ["Toyota Camry"], ["BMW 3 Series", "Hyundai Elantra"]),
])
def test_history_status_filter(client, status, shown, hidden):
    login(client)
    rows = history_rows(client.get(f"/history?status={status}").get_data(as_text=True))
    assert all(v in rows for v in shown) and not any(v in rows for v in hidden)


def test_history_only_shows_own_rentals(client):
    login(client, "chris@example.com")
    rows = history_rows(client.get("/history").get_data(as_text=True))
    assert "Ford Explorer" in rows  # Chris's own rental
    assert "BMW 3 Series" not in rows and "Toyota Camry" not in rows  # Jane's


def test_history_empty_for_new_customer(client):
    client.post("/signup", data={"name": "New Person", "email": "new@example.com",
                                 "password": "longenough", "csrf_token": csrf(client)})
    assert b"You haven't rented a car yet" in client.get("/history").data


def test_new_booking_shows_in_history(client):
    login(client)
    reserve(client, "V010", D(0), D(2))  # picks up today, so it's a current rental
    rows = history_rows(client.get("/history?status=Active").get_data(as_text=True))
    assert "Ford F-150" in rows and "$190" in rows


def test_history_pagination(client, app):
    with app.app_context():
        db = store.get_db()
        for n in range(12):  # 12 extra completed rentals for Jane -> 16 total
            db.execute("INSERT INTO reservations (user_id, vehicle_id, pickup_date, return_date, total_price)"
                       " VALUES (1, 'V009', ?, ?, 96)", (D(-200 + 5 * n), D(-198 + 5 * n)))
        db.commit()
    login(client)
    html = client.get("/history").get_data(as_text=True)
    assert "Showing 10 of 16 records" in html and "Page 1 of 2" in html
    html = client.get("/history?page=2").get_data(as_text=True)
    assert "Showing 6 of 16 records" in html and "Page 2 of 2" in html
    assert "Page 2 of 2" in client.get("/history?page=99").get_data(as_text=True)


def test_history_requires_customer(client):
    assert client.get("/history").status_code == 302  # not logged in
    login(client, "staff@example.com", "staff123", "staff")
    assert client.get("/history").status_code == 403


@pytest.mark.parametrize("pickup,ret,status,expected", [
    (-6, -3, "Confirmed", "Completed"),
    (-1, 0, "Confirmed", "Active"),      # return day counts as current
    (0, 3, "Confirmed", "Active"),       # pickup day
    (2, 5, "Confirmed", "Upcoming"),
    (-6, -3, "Cancelled", "Cancelled"),
])
def test_rental_status_rules(pickup, ret, status, expected):
    r = {"pickup_date": D(pickup), "return_date": D(ret), "status": status}
    assert store.rental_status(r, D(0)) == expected


# ----------------------------------------------------------------- UI-05 manage reservations
def res_id_for(app, user_id, vehicle_id, pickup):
    with app.app_context():
        return store.get_db().execute(
            "SELECT id FROM reservations WHERE user_id = ? AND vehicle_id = ? AND pickup_date = ?",
            (user_id, vehicle_id, pickup)).fetchone()[0]


def res_status(app, rid):
    with app.app_context():
        return store.get_db().execute("SELECT status FROM reservations WHERE id = ?", (rid,)).fetchone()[0]


def cancel(client, rid):
    return client.post(f"/reservations/{rid}/cancel", data={"csrf_token": csrf(client)})


def current_section(html):
    return html.split("Past reservations")[0]


def test_my_reservations_lists_upcoming_and_active(client, app):
    login(client)  # Jane: Camry today (active), CR-V in 5 days (upcoming)
    html = client.get("/reservations").get_data(as_text=True)
    current = current_section(html)
    assert "Toyota Camry" in current and "Active" in current
    assert "Honda CR-V" in current and "Upcoming" in current
    assert "BMW 3 Series" not in current               # completed -> past section
    assert "Past reservations" in html and "BMW 3 Series" in html
    crv = res_id_for(app, 1, "V002", D(5))
    camry = res_id_for(app, 1, "V001", D(0))
    assert f"/reservations/{crv}/cancel" in html       # far enough ahead to cancel
    assert f"/reservations/{camry}/cancel" not in html  # already picked up
    assert "Rental in progress" in current


def test_cancel_asks_for_confirmation_first(client, app):
    login(client)
    crv = res_id_for(app, 1, "V002", D(5))
    html = client.get(f"/reservations/{crv}/cancel").get_data(as_text=True)
    assert f"Cancel reservation R-{crv}?" in html and "Yes, cancel reservation" in html
    assert res_status(app, crv) == "Confirmed"          # nothing changed yet


def test_cancel_reservation(client, app):
    login(client)
    crv = res_id_for(app, 1, "V002", D(5))
    r = cancel(client, crv)
    assert r.status_code == 302 and r.headers["Location"].endswith("/reservations")
    assert res_status(app, crv) == "Cancelled"
    html = client.get("/reservations").get_data(as_text=True)
    assert f"R-{crv} has been cancelled" in html
    assert "Honda CR-V" not in current_section(html)
    assert "Reservation cancelled" in client.get(f"/reservations/{crv}").get_data(as_text=True)


def test_cancelled_booking_frees_the_car_in_search(client, app):
    login(client)
    html = client.get(f"/home?pickup={D(6)}&return={D(8)}&type=SUV").get_data(as_text=True)
    assert "Honda CR-V" not in html
    cancel(client, res_id_for(app, 1, "V002", D(5)))
    html = client.get(f"/home?pickup={D(6)}&return={D(8)}&type=SUV").get_data(as_text=True)
    assert "Honda CR-V" in html
    assert reserve(client, "V002", D(6), D(8)).headers["Location"].startswith("/reservations/")


def test_cancelled_booking_shows_in_history(client, app):
    login(client)
    cancel(client, res_id_for(app, 1, "V002", D(5)))
    rows = history_rows(client.get("/history?status=Cancelled").get_data(as_text=True))
    assert "Honda CR-V" in rows


def test_cancelled_booking_leaves_staff_dashboard(client, app):
    crv = res_id_for(app, 1, "V002", D(5))
    staff = app.test_client()
    login(staff, "staff@example.com", "staff123", "staff")
    assert f"R-{crv}" in staff.get(f"/staff/dashboard?date={D(6)}").get_data(as_text=True)
    login(client)
    cancel(client, crv)
    html = staff.get(f"/staff/dashboard?date={D(6)}").get_data(as_text=True)
    assert f"R-{crv}" not in html                       # gone from daily report and recent bookings


def test_cannot_cancel_after_pickup_or_deadline(client, app):
    login(client)
    camry = res_id_for(app, 1, "V001", D(0))           # picked up today
    r = cancel(client, camry)
    assert res_status(app, camry) == "Confirmed"
    assert b"up to 24 hours before pickup" in client.get(r.headers["Location"]).data
    assert client.get(f"/reservations/{camry}/cancel").status_code == 302  # no confirm page


def test_cannot_cancel_twice(client, app):
    login(client)
    crv = res_id_for(app, 1, "V002", D(5))
    cancel(client, crv)
    r = cancel(client, crv)
    assert b"already cancelled" in client.get(r.headers["Location"]).data


def test_cannot_cancel_someone_elses_reservation(client, app):
    saras = res_id_for(app, 3, "V005", D(2))
    login(client)  # Jane
    assert client.get(f"/reservations/{saras}/cancel").status_code == 404
    assert cancel(client, saras).status_code == 404
    assert res_status(app, saras) == "Confirmed"


def test_cancel_requires_customer_and_csrf(client, app):
    crv = res_id_for(app, 1, "V002", D(5))
    assert client.get("/reservations").status_code == 302
    login(client, "staff@example.com", "staff123", "staff")
    assert client.get("/reservations").status_code == 403
    assert cancel(client, crv).status_code == 403
    login(client)
    assert client.post(f"/reservations/{crv}/cancel").status_code == 400  # no CSRF token
    assert res_status(app, crv) == "Confirmed"


def test_my_reservations_empty_state(client):
    client.post("/signup", data={"name": "New Person", "email": "new@example.com",
                                 "password": "longenough", "csrf_token": csrf(client)})
    assert b"You have no upcoming reservations" in client.get("/reservations").data


@pytest.mark.parametrize("now,allowed", [
    (datetime.combine(date.today() + timedelta(days=1), time(9, 59)), True),   # 24h + 1 min before
    (datetime.combine(date.today() + timedelta(days=1), time(10, 0)), False),  # exactly 24h before
    (datetime.combine(date.today() + timedelta(days=2), time(8, 0)), False),   # pickup morning
])
def test_cancel_deadline_rule(now, allowed):
    r = {"status": "Confirmed", "pickup_date": D(2)}   # collected at 10:00 on day 2
    assert (store.cancel_block_reason(r, now) is None) is allowed


# ----------------------------------------------------------------- UI-06 modify reservation
def change_dates(client, rid, pickup, ret):
    return client.post(f"/reservations/{rid}/change",
                       data={"pickup": pickup, "return": ret, "csrf_token": csrf(client)})


def booking(app, rid):
    with app.app_context():
        return store.get_db().execute("SELECT * FROM reservations WHERE id = ?", (rid,)).fetchone()


def jane_crv(app):
    """Jane's upcoming Honda CR-V: 4 days from D(5) to D(9) at $65/day."""
    return res_id_for(app, 1, "V002", D(5))


def test_change_dates(client, app):
    rid = jane_crv(app)
    login(client)
    html = client.get(f"/reservations/{rid}/change").get_data(as_text=True)
    assert f"Change dates for R-{rid}" in html and f'value="{D(5)}"' in html and "4 days × $65 = $260" in html
    r = change_dates(client, rid, D(20), D(23))
    assert r.status_code == 302 and r.headers["Location"].endswith(f"/reservations/{rid}")
    b = booking(app, rid)
    assert (b["pickup_date"], b["return_date"], b["total_price"], b["status"]) == (D(20), D(23), 195, "Confirmed")
    html = client.get(f"/reservations/{rid}").get_data(as_text=True)
    assert "New total: $195 (was $260)" in html and "3 days × $65" in html


def test_change_can_overlap_own_old_dates(client, app):
    rid = jane_crv(app)
    login(client)
    assert change_dates(client, rid, D(6), D(11)).status_code == 302  # extend by a day, shifted by one
    assert booking(app, rid)["total_price"] == 65 * 5


def test_change_frees_old_dates_and_shows_new_ones_to_staff(client, app):
    rid = jane_crv(app)
    login(client)
    change_dates(client, rid, D(30), D(33))
    with app.app_context():  # the old dates are free again for other customers
        assert store.is_vehicle_available(store.get_db(), "V002", D(5), D(9))
    staff_login(client)
    assert "Jane Doe" in daily_report(client.get(f"/staff/dashboard?date={D(31)}").get_data(as_text=True))
    assert "Honda CR-V" not in daily_report(client.get(f"/staff/dashboard?date={D(6)}").get_data(as_text=True))


def test_change_blocked_by_another_booking(client, app):
    rid = jane_crv(app)
    login(client)
    r = change_dates(client, rid, D(0), D(3))  # Sara has the CR-V until D(1)
    assert r.status_code == 400 and "already booked for some of those days" in r.get_data(as_text=True)
    assert booking(app, rid)["pickup_date"] == D(5)  # unchanged


@pytest.mark.parametrize("pickup,ret,message", [
    (D(5), D(9), "Those are the dates you already have"),
    (D(12), D(10), "Return date must be after the pickup date."),
    (D(-1), D(3), "Pickup date can&#39;t be in the past."),
    (D(10), D(80), "at most 60 days"),
    ("", D(10), "Please choose a pickup and return date."),
])
def test_change_validation(client, app, pickup, ret, message):
    rid = jane_crv(app)
    login(client)
    r = change_dates(client, rid, pickup, ret)
    html = r.get_data(as_text=True)
    assert r.status_code == 400 and message in html and 'aria-invalid="true"' in html
    assert booking(app, rid)["total_price"] == 260


def test_change_keeps_booked_rate_after_price_change(client, app):
    rid = jane_crv(app)
    with app.app_context():
        store.get_db().execute("UPDATE vehicles SET price_per_day = 100 WHERE id = 'V002'")
        store.get_db().commit()
    login(client)
    assert "4 days × $65" in client.get(f"/reservations/{rid}").get_data(as_text=True)
    change_dates(client, rid, D(5), D(7))
    assert booking(app, rid)["total_price"] == 130  # 2 days at the original $65, not $100


def test_change_blocked_when_car_in_maintenance(client, app):
    rid = jane_crv(app)
    with app.app_context():
        store.get_db().execute("UPDATE vehicles SET status = 'Maintenance' WHERE id = 'V002'")
        store.get_db().commit()
    login(client)
    r = change_dates(client, rid, D(20), D(22))
    assert r.status_code == 400 and "in maintenance" in r.get_data(as_text=True)


def test_change_not_allowed_within_24_hours_or_when_cancelled(client, app):
    camry = res_id_for(app, 1, "V001", D(0))  # Jane picks this up today
    login(client)
    r = client.get(f"/reservations/{camry}/change")
    assert r.status_code == 302 and r.headers["Location"].endswith("/reservations")
    assert "up to 24 hours before pickup" in client.get("/reservations").get_data(as_text=True)
    assert change_dates(client, camry, D(10), D(12)).status_code == 302
    assert booking(app, camry)["pickup_date"] == D(0)
    rid = jane_crv(app)
    cancel(client, rid)
    assert client.get(f"/reservations/{rid}/change").status_code == 302
    assert "is cancelled" in client.get("/reservations").get_data(as_text=True)


def test_change_only_own_reservations(client, app):
    saras = res_id_for(app, 3, "V005", D(2))
    login(client)  # Jane
    assert client.get(f"/reservations/{saras}/change").status_code == 404
    assert change_dates(client, saras, D(20), D(22)).status_code == 404
    assert client.get("/reservations/999999/change").status_code == 404
    staff_login(client)
    assert client.get(f"/reservations/{saras}/change").status_code == 403


def test_change_button_only_on_changeable_bookings(client, app):
    rid, camry = jane_crv(app), res_id_for(app, 1, "V001", D(0))
    login(client)
    html = client.get("/reservations").get_data(as_text=True)
    assert f"/reservations/{rid}/change" in html and f"/reservations/{camry}/change" not in html
    assert f"/reservations/{rid}/change" in client.get(f"/reservations/{rid}").get_data(as_text=True)


def test_change_needs_csrf(client, app):
    rid = jane_crv(app)
    login(client)
    r = client.post(f"/reservations/{rid}/change", data={"pickup": D(20), "return": D(22)})
    assert r.status_code == 400 and booking(app, rid)["pickup_date"] == D(5)


# ----------------------------------------------------------------- UI-07 profile & account
def save_profile(client, name="Jane Doe", email="customer@example.com"):
    return client.post("/profile", data={"name": name, "email": email, "csrf_token": csrf(client)})


def new_password(client, current="password123", new="newpass456", confirm=None):
    return client.post("/profile/password", data={
        "current_password": current, "new_password": new,
        "confirm_password": new if confirm is None else confirm, "csrf_token": csrf(client)})


def test_profile_requires_customer(client):
    assert client.get("/profile").status_code == 302  # logged out -> login page
    login(client, "staff@example.com", "staff123", "staff")
    assert client.get("/profile").status_code == 403
    assert client.post("/profile/password", data={"csrf_token": csrf(client)}).status_code == 403


def test_profile_shows_details_and_summary(client, app):
    login(client)
    html = client.get("/profile").get_data(as_text=True)
    assert 'value="Jane Doe"' in html and 'value="customer@example.com"' in html
    with app.app_context():
        s = store.account_summary(store.get_db(), 1, D(0))
    # Jane: RAV4 and BMW (completed), today's Camry, upcoming CR-V; the Elantra was cancelled.
    assert s == {"bookings": 4, "upcoming": 1, "completed": 2,
                 "spent": 120 * 3 + 70 * 3 + 45 * 3 + 65 * 4}
    assert f"${s['spent']:,}" in html
    assert 'aria-current="page" class="active">Profile' in html


def test_update_name_and_email(client):
    login(client)
    r = save_profile(client, "Jane Smith", "  Jane.Smith@Example.com ")
    assert r.status_code == 302 and r.headers["Location"].endswith("/profile")
    html = client.get("/profile").get_data(as_text=True)
    assert "Your details have been updated." in html
    assert 'value="jane.smith@example.com"' in html  # trimmed and lower-cased
    assert "Jane Smith" in client.get("/home").get_data(as_text=True)  # top bar uses the new name
    # The new email is what she logs in with now.
    client.post("/logout", data={"csrf_token": csrf(client)})
    assert login(client).status_code == 401
    assert login(client, "jane.smith@example.com").status_code == 302


@pytest.mark.parametrize("name,email,message", [
    ("", "customer@example.com", "Enter your name."),
    ("x" * 61, "customer@example.com", "under 60 characters"),
    ("Jane", "", "Enter your email address."),
    ("Jane", "not-an-email", "Enter a valid email address"),
    ("Jane", "michael@example.com", "Another account already uses that email."),
])
def test_update_profile_validation(client, name, email, message):
    login(client)
    r = save_profile(client, name, email)
    html = r.get_data(as_text=True)
    assert r.status_code == 400 and message in html and 'aria-invalid="true"' in html
    # Nothing was saved.
    assert 'value="Jane Doe"' in client.get("/profile").get_data(as_text=True)


def test_keeping_own_email_is_allowed(client):
    login(client)
    assert save_profile(client, "Jane D.", "customer@example.com").status_code == 302


def test_change_password(client):
    login(client)
    r = new_password(client)
    assert r.status_code == 302
    assert "Your password has been changed." in client.get("/profile").get_data(as_text=True)
    client.post("/logout", data={"csrf_token": csrf(client)})
    assert login(client).status_code == 401  # old password no longer works
    assert login(client, password="newpass456").status_code == 302


@pytest.mark.parametrize("current,new,confirm,message", [
    ("", "newpass456", None, "Enter your current password."),
    ("wrongpass", "newpass456", None, "That isn&#39;t your current password."),
    ("password123", "short", None, "at least 8 characters"),
    ("password123", "password123", None, "must be different"),
    ("password123", "newpass456", "newpass457", "don&#39;t match"),
])
def test_change_password_validation(client, current, new, confirm, message):
    login(client)
    r = new_password(client, current, new, confirm)
    html = r.get_data(as_text=True)
    assert r.status_code == 400 and message in html and "wasn't changed" in html
    assert "newpass" not in html.split("</form>")[-2]  # passwords are never echoed back
    client.post("/logout", data={"csrf_token": csrf(client)})
    assert login(client).status_code == 302  # old password still works


def test_profile_forms_need_csrf(client):
    login(client)
    assert client.post("/profile", data={"name": "X", "email": "x@example.com"}).status_code == 400
    assert client.post("/profile/password", data={"current_password": "password123",
                                                  "new_password": "newpass456",
                                                  "confirm_password": "newpass456"}).status_code == 400


# ----------------------------------------------------------------- REP-02 vehicle utilization
def staff_login(client):
    login(client, "staff@example.com", "staff123", "staff")


def report(app, days):
    with app.app_context():
        start, end = store.report_period(days, date.today())
        vehicles, by_type, summary = store.utilization_report(store.get_db(), start, end)
    return {v["id"]: v for v in vehicles}, by_type, summary


def log_km(client, rid, km):
    return client.post(f"/staff/reports/returns/{rid}", data={"km": km, "csrf_token": csrf(client)})


def vehicle(app, vid):
    with app.app_context():
        return store.get_db().execute("SELECT * FROM vehicles WHERE id = ?", (vid,)).fetchone()


def test_reports_require_staff(client):
    assert client.get("/staff/reports").status_code == 302
    login(client)
    assert client.get("/staff/reports").status_code == 403


def test_report_lists_every_vehicle_with_maintenance_status(client):
    staff_login(client)
    html = client.get("/staff/reports").get_data(as_text=True)
    for name, _type in [(v[1], v[2]) for v in store.SEED_VEHICLES]:
        assert name in html
    # Seed: Explorer 10,400 km since service, Camry 8,400, Golf in the workshop
    assert "Service due" in html and "Service soon" in html and "In maintenance" in html
    assert "Mark serviced" in html


def test_utilization_counts_days_inside_the_period(app):
    vehicles, _, summary = report(app, 30)
    # CR-V: Sara day -2..1 (3 days inside, period ends tonight) + Chris -10..-6 (4 days)
    assert vehicles["V002"]["rentals"] == 2 and vehicles["V002"]["days_rented"] == 7
    assert vehicles["V002"]["utilization"] == pytest.approx(7 / 30)
    # Explorer: Sara -28..-21 (7) + Chris -6..-3 (3)
    assert vehicles["V003"]["days_rented"] == 10
    assert summary["period_days"] == 30
    assert summary["utilization"] == pytest.approx(
        sum(v["days_rented"] for v in vehicles.values()) / (10 * 30))
    week, _, _ = report(app, 7)
    assert week["V003"]["days_rented"] == 3  # Sara's earlier rental is outside the week


def test_utilization_ignores_cancelled_bookings(app):
    vehicles, _, _ = report(app, 30)
    assert vehicles["V007"]["rentals"] == 0  # Jane's Elantra booking was cancelled


def test_km_driven_counts_rentals_returned_in_period(app):
    vehicles, _, summary = report(app, 30)
    assert vehicles["V003"]["km_driven"] == 1150  # Sara's; Chris's return isn't logged yet
    assert vehicles["V002"]["km_driven"] == 520
    assert summary["km_driven"] == sum(v["km_driven"] for v in vehicles.values())


def test_report_sorted_most_used_first(app):
    vehicles, _, summary = report(app, 30)
    utils = [v["utilization"] for v in vehicles.values()]
    assert utils == sorted(utils, reverse=True)
    assert summary["top"]["id"] == next(iter(vehicles))


def test_report_by_vehicle_type(app):
    vehicles, by_type, _ = report(app, 30)
    types = {t["type"]: t for t in by_type}
    assert types["SUV"]["vehicles"] == 4 and types["Truck"]["vehicles"] == 1
    assert sum(t["days_rented"] for t in by_type) == sum(v["days_rented"] for v in vehicles.values())
    suv_days = sum(v["days_rented"] for v in vehicles.values() if v["type"] == "SUV")
    assert types["SUV"]["utilization"] == pytest.approx(suv_days / (4 * 30))


def test_report_period_choice(client):
    staff_login(client)
    assert b"(7 days)" in client.get("/staff/reports?days=7").data
    assert b"(30 days)" in client.get("/staff/reports?days=999").data  # unknown -> default


@pytest.mark.parametrize("since,status,expected", [
    (2000, "Available", "OK"),
    (8000, "Available", "Service soon"),
    (10000, "Available", "Service due"),
    (15000, "Maintenance", "In maintenance"),
])
def test_maintenance_status_rules(since, status, expected):
    v = {"mileage_km": 30000 + since, "last_service_km": 30000, "status": status}
    assert store.maintenance_status(v) == expected


def test_log_return_km_updates_odometer(client, app):
    rid = res_id_for(app, 4, "V003", D(-6))  # Chris's Explorer, returned 3 days ago
    staff_login(client)
    html = client.get("/staff/reports").get_data(as_text=True)
    assert "Returns to log" in html and f"R-{rid}" in html
    r = log_km(client, rid, 380)
    assert r.status_code == 302
    assert vehicle(app, "V003")["mileage_km"] == 41200 + 380
    html = client.get(r.headers["Location"]).get_data(as_text=True)
    assert "Logged 380 km" in html and "Returns to log" not in html
    vehicles, _, _ = report(app, 30)
    assert vehicles["V003"]["km_driven"] == 1150 + 380


def test_logged_km_shows_on_customer_details_page(client, app):
    staff = app.test_client()
    staff_login(staff)
    log_km(staff, res_id_for(app, 4, "V003", D(-6)), 380)
    login(client)
    assert "41,580 km" in client.get("/vehicles/V003").get_data(as_text=True)


@pytest.mark.parametrize("km", ["", "-5", "abc", "20001"])
def test_log_return_rejects_bad_km(client, app, km):
    rid = res_id_for(app, 4, "V003", D(-6))
    staff_login(client)
    r = log_km(client, rid, km)
    assert b"whole number from 0 to 20,000" in client.get(r.headers["Location"]).data
    assert vehicle(app, "V003")["mileage_km"] == 41200


def test_log_return_only_once_and_only_finished_rentals(client, app):
    staff_login(client)
    already = res_id_for(app, 1, "V004", D(-40))     # Jane's BMW, km already logged
    future = res_id_for(app, 1, "V002", D(5))         # hasn't happened yet
    cancelled = res_id_for(app, 1, "V007", D(-15))
    r = log_km(client, already, 100)
    assert b"already been logged" in client.get(r.headers["Location"]).data
    for rid in (future, cancelled):
        r = log_km(client, rid, 100)
        assert b"Only finished rentals" in client.get(r.headers["Location"]).data
    assert vehicle(app, "V004")["mileage_km"] == 18900 and vehicle(app, "V002")["mileage_km"] == 34500


def test_mark_serviced_resets_counter(client, app):
    staff_login(client)
    r = client.post("/staff/vehicles/V003/serviced", data={"csrf_token": csrf(client), "days": 7})
    assert r.headers["Location"].endswith("/staff/reports?days=7#veh-V003")
    v = vehicle(app, "V003")
    assert v["last_service_km"] == v["mileage_km"]
    vehicles, _, summary = report(app, 30)
    assert vehicles["V003"]["maintenance"] == "OK" and summary["service_due"] == 0
    assert client.post("/staff/vehicles/V999/serviced", data={"csrf_token": csrf(client)}).status_code == 404


def test_mark_serviced_takes_car_out_of_maintenance(client, app):
    staff_login(client)
    assert vehicle(app, "V006")["status"] == "Maintenance"
    r = client.post("/staff/vehicles/V006/serviced", data={"csrf_token": csrf(client), "days": 30},
                    follow_redirects=True)
    assert "out of maintenance" in r.get_data(as_text=True)
    v = vehicle(app, "V006")
    assert v["status"] == "Available" and v["last_service_km"] == v["mileage_km"]
    vehicles, _, _ = report(app, 30)
    assert vehicles["V006"]["maintenance"] == "OK"  # badge is OK, so the button is gone


def test_report_actions_require_staff_and_csrf(client, app):
    rid = res_id_for(app, 4, "V003", D(-6))
    login(client)  # customer
    assert log_km(client, rid, 100).status_code == 403
    assert client.post("/staff/vehicles/V003/serviced", data={"csrf_token": csrf(client)}).status_code == 403
    staff_login(client)
    assert client.post(f"/staff/reports/returns/{rid}", data={"km": 100}).status_code == 400
    assert vehicle(app, "V003")["mileage_km"] == 41200


def test_old_database_gets_new_columns(tmp_path):
    """A car_rental.db made before REP-02 is upgraded when the app starts."""
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.executescript("""
        CREATE TABLE users (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL, role TEXT NOT NULL);
        CREATE TABLE vehicles (id TEXT PRIMARY KEY, name TEXT NOT NULL, type TEXT NOT NULL,
            category TEXT NOT NULL, price_per_day INTEGER NOT NULL, seats INTEGER NOT NULL,
            transmission TEXT NOT NULL, fuel_type TEXT NOT NULL, mileage_km INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'Available');
        CREATE TABLE reservations (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
            vehicle_id TEXT NOT NULL, pickup_date TEXT NOT NULL, return_date TEXT NOT NULL,
            total_price INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'Confirmed',
            created_at TEXT NOT NULL DEFAULT (datetime('now')));
        INSERT INTO users (name, email, password_hash, role) VALUES ('X', 'x@example.com', 'h', 'staff');
        INSERT INTO vehicles VALUES ('V001', 'Toyota Camry', 'Sedan', 'Economy', 45, 5,
            'Automatic', 'Petrol', 28000, 'Available');
    """)
    old.commit()
    old.close()
    app = create_app({"TESTING": True, "DATABASE": str(path)})
    with app.app_context():
        db = store.get_db()
        v = db.execute("SELECT * FROM vehicles WHERE id = 'V001'").fetchone()
        assert v["last_service_km"] == 28000  # treated as just serviced
        assert "km_driven" in [c[1] for c in db.execute("PRAGMA table_info(reservations)")]
        # UI-08: chauffeur cost column and table are added too.
        assert "chauffeur_total" in [c[1] for c in db.execute("PRAGMA table_info(reservations)")]
        assert store.drivers_booked(db, D(1)) == 0


# ----------------------------------------------------------------- REP-03 customer preferences
def preferences(app, days):
    with app.app_context():
        start, end = store.report_period(days, date.today())
        return store.preference_report(store.get_db(), start, end)


def test_preferences_require_staff(client):
    for url in ("/staff/reports/preferences", "/staff/reports/preferences.csv"):
        assert client.get(url).status_code == 302  # logged out -> login page
    login(client)  # customer
    for url in ("/staff/reports/preferences", "/staff/reports/preferences.csv"):
        assert client.get(url).status_code == 403


def test_preference_report_counts_last_30_days(app):
    r = preferences(app, 30)
    s = r["summary"]
    # Seed bookings picked up in the last 30 days: 9 confirmed + Jane's cancelled Elantra.
    assert s["bookings"] == 9 and s["customers"] == 4
    assert s["cancelled"] == 1 and s["cancel_rate"] == pytest.approx(0.1)
    assert s["top_types"]["name"] == "SUV" and s["top_categories"]["name"] == "Standard"
    assert [t["name"] for t in r["types"]] == ["SUV", "Sedan", "Truck", "Hatchback"]
    assert r["types"][0]["bookings"] == 6 and r["types"][0]["share"] == pytest.approx(6 / 9)
    # Cars nobody booked are still listed, at the bottom.
    assert [v["bookings"] for v in r["vehicles"][-3:]] == [0, 0, 0]
    assert len(r["vehicles"]) == 10
    # The cancelled Elantra isn't counted as a preference.
    assert next(v for v in r["vehicles"] if v["id"] == "V007")["bookings"] == 0


def test_preference_report_customer_favourites(app):
    customers = {c["name"]: c for c in preferences(app, 30)["customers"]}
    sara = customers["Sara Lee"]  # Explorer, Sportage and CR-V: all SUVs
    assert (sara["bookings"], sara["days"], sara["fav_type"]) == (3, 14, "SUV")
    # Michael: one Truck (5 days) and one Sedan (3 days) -> the longer rental wins the tie.
    assert customers["Michael Brown"]["fav_type"] == "Truck"
    # Jane: RAV4 and Camry, 3 days each -> her most recent choice wins.
    assert (customers["Jane Doe"]["fav_type"], customers["Jane Doe"]["fav_category"]) == ("Sedan", "Economy")


def test_preference_report_rental_length_and_trend(app):
    r = preferences(app, 30)
    assert [x["name"] for x in r["lengths"]] == ["1–2 days", "3–4 days", "5–7 days", "8+ days"]
    assert sum(x["bookings"] for x in r["lengths"]) == 9
    assert r["trend_step"] == 1 and len(r["trend"]) == 30
    assert sum(t["bookings"] for t in r["trend"]) == 9
    r90 = preferences(app, 90)
    assert r90["trend_step"] == 7 and sum(t["bookings"] for t in r90["trend"]) == r90["summary"]["bookings"]


def test_preferences_page(client):
    staff_login(client)
    html = client.get("/staff/reports/preferences?days=30").get_data(as_text=True)
    assert "Customer Preference Report" in html and "Most popular vehicles" in html
    assert "Most booked: <strong>SUV</strong>" in html and "Export CSV" in html
    assert 'aria-current="page">Customer preferences' in html  # tab
    assert "/staff/reports/preferences.csv?days=30" in html
    # Periods: 7 and 90 work, anything else falls back to 30.
    for days in (7, 90):
        assert f"({days} days)" in client.get(f"/staff/reports/preferences?days={days}").get_data(as_text=True)
    assert "(30 days)" in client.get("/staff/reports/preferences?days=5").get_data(as_text=True)
    # The utilization report links across to it.
    assert "/staff/reports/preferences?days=7" in client.get("/staff/reports?days=7").get_data(as_text=True)


def test_preferences_csv_export(client):
    staff_login(client)
    r = client.get("/staff/reports/preferences.csv?days=30")
    assert r.status_code == 200 and r.mimetype == "text/csv"
    assert f"customer-preferences-last-30-days-{D(0)}.csv" in r.headers["Content-Disposition"]
    lines = r.get_data(as_text=True).splitlines()
    assert lines[0].startswith("Section,Name,Type,Category,Bookings,Share (%)")
    sections = [line.split(",")[0] for line in lines[1:]]
    assert sections.count("Vehicle") == 10 and sections.count("Type") == 4
    assert sections.count("Category") == 4 and sections.count("Rental length") == 4
    assert sections.count("Customer") == 4
    assert "Type,SUV,,,6,66.7," in r.get_data(as_text=True)


def test_preferences_with_no_bookings(client, app):
    with app.app_context():
        store.get_db().execute("DELETE FROM chauffeur_days")
        store.get_db().execute("DELETE FROM reservations")
        store.get_db().commit()
    staff_login(client)
    html = client.get("/staff/reports/preferences").get_data(as_text=True)
    assert "No bookings picked up in this period" in html
    assert client.get("/staff/reports/preferences.csv").status_code == 200


def test_new_booking_and_cancellation_update_preferences(client, app):
    before = preferences(app, 7)["summary"]
    login(client)
    r = client.post("/vehicles/V009/reserve", data={"pickup": D(0), "return": D(2), "csrf_token": csrf(client)})
    assert r.status_code == 302
    after = preferences(app, 7)
    assert after["summary"]["bookings"] == before["bookings"] + 1
    assert next(v for v in after["vehicles"] if v["id"] == "V009")["bookings"] == 1
    # A booking that's later cancelled moves into the cancellation rate instead.
    with app.app_context():
        store.get_db().execute("UPDATE reservations SET status = 'Cancelled' WHERE vehicle_id = 'V009'"
                               " AND pickup_date = ?", (D(0),))
        store.get_db().commit()
    final = preferences(app, 7)["summary"]
    assert final["bookings"] == before["bookings"] and final["cancelled"] == before["cancelled"] + 1


# ----------------------------------------------------------------- VEH-01 manage vehicles
NEW_CAR = {"name": "Toyota Corolla", "type": "Sedan", "category": "Economy", "price_per_day": "50",
           "seats": "5", "transmission": "Automatic", "fuel_type": "Hybrid", "mileage_km": "1200",
           "status": "Available"}


def add_car(client, **changes):
    return client.post("/staff/vehicles/new", data=dict(NEW_CAR, csrf_token=csrf(client), **changes))


def edit_car(client, vid, **changes):
    v = dict(NEW_CAR, name="Ford Explorer XLT", type="SUV", category="Premium", price_per_day="99", seats="7")
    return client.post(f"/staff/vehicles/{vid}/edit", data=dict(v, csrf_token=csrf(client), **changes))


def set_status(client, vid, status):
    return client.post(f"/staff/vehicles/{vid}/status", data={"status": status, "csrf_token": csrf(client)})


def test_vehicle_pages_require_staff(client):
    for url in ["/staff/vehicles", "/staff/vehicles/new", "/staff/vehicles/V001/edit"]:
        assert client.get(url).status_code == 302
    login(client)
    for url in ["/staff/vehicles", "/staff/vehicles/new", "/staff/vehicles/V001/edit"]:
        assert client.get(url).status_code == 403
    assert add_car(client).status_code == 403
    assert set_status(client, "V001", "Maintenance").status_code == 403


def test_vehicle_list_shows_whole_fleet(client):
    staff_login(client)
    html = client.get("/staff/vehicles").get_data(as_text=True)
    for vid, name, *_ in store.SEED_VEHICLES:
        assert vid in html and name in html
    assert "10 vehicles total" in html
    assert "Set to Maintenance" in html and "Set Available" in html  # Golf is in maintenance


@pytest.mark.parametrize("query,shown,hidden", [
    ("q=toyota", ["Toyota Camry", "Toyota RAV4"], ["Honda CR-V"]),
    ("q=V010", ["Ford F-150"], ["Ford Explorer"]),
    ("type=Hatchback", ["Volkswagen Golf", "Mazda3 Sport"], ["Toyota Camry"]),
    ("category=Luxury", ["BMW 3 Series"], ["Toyota Camry"]),
    ("status=Maintenance", ["Volkswagen Golf"], ["Mazda3 Sport"]),
    ("type=SUV&category=Standard", ["Honda CR-V", "Toyota RAV4", "Kia Sportage"], ["Ford Explorer"]),
])
def test_vehicle_search_and_filters(client, query, shown, hidden):
    staff_login(client)
    html = client.get(f"/staff/vehicles?{query}").get_data(as_text=True)
    rows = html.split("<tbody>")[1].split("</tbody>")[0]
    assert all(v in rows for v in shown) and not any(v in rows for v in hidden)
    assert "Showing" in html


def test_add_vehicle(client, app):
    staff_login(client)
    r = add_car(client)
    assert r.status_code == 302 and r.headers["Location"].endswith("/staff/vehicles")
    v = vehicle(app, "V011")
    assert v["name"] == "Toyota Corolla" and v["price_per_day"] == 50 and v["fuel_type"] == "Hybrid"
    assert v["mileage_km"] == 1200 and v["last_service_km"] == 1200  # new car counts as serviced
    assert b"added as V011" in client.get("/staff/vehicles").data


def test_new_vehicle_appears_in_customer_search_and_can_be_booked(client, app):
    staff = app.test_client()
    staff_login(staff)
    add_car(staff)
    login(client)
    assert "Toyota Corolla" in client.get(f"/home?pickup={D(20)}&return={D(23)}&type=Sedan").get_data(as_text=True)
    assert reserve(client, "V011", D(20), D(23)).headers["Location"].startswith("/reservations/")


def test_vehicle_added_in_maintenance_is_hidden(client, app):
    staff = app.test_client()
    staff_login(staff)
    add_car(staff, status="Maintenance")
    login(client)
    assert "Toyota Corolla" not in client.get(f"/home?pickup={D(20)}&return={D(23)}").get_data(as_text=True)


@pytest.mark.parametrize("field,value,message", [
    ("name", "", "Enter the vehicle name."),
    ("name", "x" * 61, "under 60 characters"),
    ("type", "Spaceship", "Choose a type."),
    ("category", "", "Choose a category."),
    ("price_per_day", "abc", "Price per day must be a whole number."),
    ("price_per_day", "0", "Price per day must be between 1 and 2,000."),
    ("seats", "20", "Seats must be between 1 and 15."),
    ("transmission", "CVT", "Choose a transmission."),
    ("fuel_type", "Coal", "Choose a fuel type."),
    ("mileage_km", "-1", "Mileage must be between 0 and 1,000,000."),
    ("status", "Stolen", "Choose an availability."),
])
def test_add_vehicle_validation(client, app, field, value, message):
    staff_login(client)
    r = add_car(client, **{field: value})
    assert r.status_code == 400 and message in r.get_data(as_text=True).replace("&#39;", "'")
    assert vehicle(app, "V011") is None


def test_add_vehicle_form_keeps_entered_values_on_error(client):
    staff_login(client)
    html = add_car(client, seats="99").get_data(as_text=True)
    assert 'value="Toyota Corolla"' in html and 'value="50"' in html


def test_edit_vehicle(client, app):
    staff_login(client)
    html = client.get("/staff/vehicles/V003/edit").get_data(as_text=True)
    assert 'value="Ford Explorer"' in html and "41,200" in html
    r = edit_car(client, "V003", mileage_km="5")
    assert r.status_code == 302
    v = vehicle(app, "V003")
    assert v["name"] == "Ford Explorer XLT" and v["price_per_day"] == 99
    assert v["mileage_km"] == 41200  # mileage can't be edited, only logged through returns


def test_price_change_only_affects_new_bookings(client, app):
    crv = res_id_for(app, 1, "V002", D(5))  # Jane booked 4 days x $65 = $260
    staff = app.test_client()
    staff_login(staff)
    edit_car(staff, "V002", name="Honda CR-V", category="Standard", price_per_day="80", seats="5")
    login(client)
    assert "$260" in client.get(f"/reservations/{crv}").get_data(as_text=True)
    assert "$240" in client.get(f"/vehicles/V002?pickup={D(20)}&return={D(23)}").get_data(as_text=True)


def test_edit_vehicle_validation_and_unknown(client, app):
    staff_login(client)
    r = edit_car(client, "V003", price_per_day="")
    assert r.status_code == 400 and b"Price per day must be a whole number" in r.data
    assert vehicle(app, "V003")["price_per_day"] == 85
    assert client.get("/staff/vehicles/V999/edit").status_code == 404


def test_set_maintenance_hides_car_and_warns_about_bookings(client, app):
    staff = app.test_client()
    staff_login(staff)
    r = set_status(staff, "V002", "Maintenance")  # CR-V: Sara on rent now, Jane in 5 days
    html = staff.get(r.headers["Location"]).get_data(as_text=True)
    assert "now in Maintenance" in html and "2 upcoming bookings" in html
    assert vehicle(app, "V002")["status"] == "Maintenance"
    login(client)
    assert "Honda CR-V" not in client.get(f"/home?pickup={D(20)}&return={D(23)}").get_data(as_text=True)
    assert "Not available for these dates" in client.get(f"/vehicles/V002?pickup={D(20)}&return={D(23)}").get_data(as_text=True)
    assert "Honda CR-V" in current_section(client.get("/reservations").get_data(as_text=True))  # booking kept


def test_set_available_returns_car_to_search(client, app):
    staff = app.test_client()
    staff_login(staff)
    html = staff.get(set_status(staff, "V006", "Available").headers["Location"]).get_data(as_text=True)
    assert "now Available" in html and "upcoming booking" not in html
    login(client)
    assert "Volkswagen Golf" in client.get(f"/home?pickup={D(20)}&return={D(23)}").get_data(as_text=True)


def test_set_status_rejects_bad_input(client):
    staff_login(client)
    assert set_status(client, "V001", "Stolen").status_code == 400
    assert set_status(client, "V999", "Maintenance").status_code == 404
    assert client.post("/staff/vehicles/V001/status", data={"status": "Maintenance"}).status_code == 400


def test_next_vehicle_id(app):
    with app.app_context():
        assert store.next_vehicle_id(store.get_db()) == "V011"


# ----------------------------------------------------------------- RES-01 staff reservations
def staff_post(client, rid, action, **data):
    return client.post(f"/staff/reservations/{rid}/{action}", data=dict(data, csrf_token=csrf(client)),
                       follow_redirects=True)


def test_staff_reservations_require_staff(client, app):
    rid = jane_crv(app)
    assert client.get("/staff/reservations").status_code == 302
    login(client)  # customer
    assert client.get("/staff/reservations").status_code == 403
    assert client.get(f"/staff/reservations/{rid}").status_code == 403
    for action in ("dates", "vehicle", "cancel"):
        assert client.post(f"/staff/reservations/{rid}/{action}",
                           data={"csrf_token": csrf(client)}).status_code == 403


def test_staff_reservations_lists_every_booking(client, app):
    staff_login(client)
    html = client.get("/staff/reservations").get_data(as_text=True)
    with app.app_context():
        total = store.get_db().execute("SELECT COUNT(*) FROM reservations").fetchone()[0]
        rows, counts = store.staff_reservations(store.get_db(), D(0))
    assert len(rows) == total == sum(counts.values()) and f"{total} reservations" in html
    assert counts["Cancelled"] == 1 and counts["Upcoming"] == 2
    assert [r["pickup_date"] for r in rows] == sorted((r["pickup_date"] for r in rows), reverse=True)
    for name in ("Jane Doe", "Michael Brown", "Sara Lee", "Chris Park"):
        assert name in html
    assert 'aria-current="page" class="active">Reservations' in html
    assert "/planned/" not in html


@pytest.mark.parametrize("q,expect", [
    ("sara", {"Sara Lee"}),
    ("chris@example.com", {"Chris Park"}),
    ("F-150", {"Michael Brown", "Sara Lee"}),
    ("V003", {"Sara Lee", "Chris Park"}),
])
def test_staff_reservations_search(app, q, expect):
    with app.app_context():
        rows, _ = store.staff_reservations(store.get_db(), D(0), q)
    assert rows and {r["customer"] for r in rows} == expect


def test_staff_reservations_search_by_number_and_status(client, app):
    rid = jane_crv(app)
    staff_login(client)
    for q in (f"R-{rid}", f"r{rid}", str(rid)):
        with app.app_context():
            rows, _ = store.staff_reservations(store.get_db(), D(0), q)
        assert [r["id"] for r in rows] == [rid]
    html = client.get("/staff/reservations?status=Cancelled").get_data(as_text=True)
    assert "Hyundai Elantra" in html and "1 reservation" in html and "Honda CR-V" not in html
    html = client.get("/staff/reservations?q=nobody-here").get_data(as_text=True)
    assert "No reservations match" in html


def test_staff_reservation_page(client, app):
    rid = jane_crv(app)
    staff_login(client)
    html = client.get(f"/staff/reservations/{rid}").get_data(as_text=True)
    assert f"Reservation R-{rid}" in html and "customer@example.com" in html and "4 days × $65" in html
    assert "Change dates" in html and "Move to another car" in html and f"Cancel R-{rid}" in html
    assert client.get("/staff/reservations/999999").status_code == 404
    # The dashboard links straight to bookings.
    assert f"/staff/reservations/{rid}" in client.get("/staff/dashboard").get_data(as_text=True)


def test_staff_change_dates_without_24_hour_rule(client, app):
    camry = res_id_for(app, 1, "V001", D(0))  # picks up today: the customer can't change it any more
    staff_login(client)
    html = staff_post(client, camry, "dates", pickup=D(0), **{"return": D(5)}).get_data(as_text=True)
    assert "dates changed. New total: $225 (was $135)" in html  # extended 3 -> 5 days at $45
    assert booking(app, camry)["return_date"] == D(5)


def test_staff_change_dates_on_active_rental(client, app):
    saras = res_id_for(app, 3, "V002", D(-2))  # out now, back D(1)
    staff_login(client)
    html = staff_post(client, saras, "dates", pickup=D(-2), **{"return": D(0)}).get_data(as_text=True)
    assert "New total: $130 (was $195)" in html  # early return
    html = staff_post(client, saras, "dates", pickup=D(-1), **{"return": D(3)}).get_data(as_text=True)
    assert "only the return date can change" in html
    html = staff_post(client, saras, "dates", pickup=D(-2), **{"return": D(-1)}).get_data(as_text=True)
    assert "can&#39;t be before today" in html
    assert booking(app, saras)["return_date"] == D(0)


@pytest.mark.parametrize("pickup,ret,message", [
    (D(5), D(9), "already has"),
    (D(-3), D(2), "Pickup date can&#39;t be in the past."),
    (D(9), D(7), "Return date must be after the pickup date."),
    (D(5), D(70), "at most 60 days"),
    (D(0), D(4), "already booked for some of those days"),  # Sara has the CR-V until D(1)
    ("", D(4), "Please choose a pickup and return date."),
])
def test_staff_change_dates_validation(client, app, pickup, ret, message):
    rid = jane_crv(app)
    staff_login(client)
    html = staff_post(client, rid, "dates", pickup=pickup, **{"return": ret}).get_data(as_text=True)
    assert message in html
    assert (booking(app, rid)["pickup_date"], booking(app, rid)["total_price"]) == (D(5), 260)


def test_staff_move_booking_to_another_car(client, app):
    rid = jane_crv(app)
    staff_login(client)
    set_status(client, "V002", "Maintenance")
    html = client.get(f"/staff/reservations/{rid}").get_data(as_text=True)
    assert "is in maintenance" in html and '<option value="V009">' in html
    assert '<option value="V002">' not in html  # not its own car
    html = staff_post(client, rid, "vehicle", vehicle_id="V009").get_data(as_text=True)
    assert "moved to the Mazda3 Sport" in html
    b = booking(app, rid)
    assert (b["vehicle_id"], b["total_price"]) == ("V009", 260)  # customer keeps the price
    login(client)  # the customer sees the new car
    assert "Mazda3 Sport" in client.get(f"/reservations/{rid}").get_data(as_text=True)


@pytest.mark.parametrize("vid,message", [
    ("V002", "already on that car"),
    ("V999", "Choose a car"),
    ("V006", "isn&#39;t free for those dates"),   # in maintenance
    ("V005", "isn&#39;t free for those dates"),   # Sara has the RAV4 D(2)-D(5)
])
def test_staff_move_booking_validation(client, app, vid, message):
    rid = jane_crv(app)
    with app.app_context():  # make the RAV4 clash with the CR-V booking
        store.get_db().execute("UPDATE reservations SET return_date = ? WHERE user_id = 3 AND vehicle_id = 'V005'",
                               (D(6),))
        store.get_db().commit()
    staff_login(client)
    assert message in staff_post(client, rid, "vehicle", vehicle_id=vid).get_data(as_text=True)
    assert booking(app, rid)["vehicle_id"] == "V002"


def test_staff_cancel(client, app):
    rid, saras = jane_crv(app), res_id_for(app, 3, "V002", D(-2))
    staff_login(client)
    html = staff_post(client, rid, "cancel").get_data(as_text=True)
    assert "has been cancelled" in html and res_status(app, rid) == "Cancelled"
    with app.app_context():
        assert store.is_vehicle_available(store.get_db(), "V002", D(5), D(9))
    assert "It can't be changed" in client.get(f"/staff/reservations/{rid}").get_data(as_text=True)
    assert "This booking is cancelled." in staff_post(client, rid, "cancel").get_data(as_text=True)
    # An active rental can't be cancelled; staff change its return date instead.
    assert "Change the return date instead" in staff_post(client, saras, "cancel").get_data(as_text=True)
    assert res_status(app, saras) == "Confirmed"


def test_staff_cannot_change_completed_bookings(client, app):
    done = res_id_for(app, 1, "V004", D(-40))
    staff_login(client)
    html = client.get(f"/staff/reservations/{done}").get_data(as_text=True)
    assert "already completed" in html and "Save dates" not in html
    assert "already completed" in staff_post(client, done, "dates", pickup=D(5), **{"return": D(7)}).get_data(as_text=True)
    assert "already completed" in staff_post(client, done, "vehicle", vehicle_id="V009").get_data(as_text=True)


def test_staff_corrections_need_csrf(client, app):
    rid = jane_crv(app)
    staff_login(client)
    assert client.post(f"/staff/reservations/{rid}/cancel").status_code == 400
    assert res_status(app, rid) == "Confirmed"


# ----------------------------------------------------------------- UI-08 chauffeur service
def reserve_with_driver(client, vid, p, r, *days):
    return client.post(f"/vehicles/{vid}/reserve", data={
        "pickup": p, "return": r, "driver_day": list(days), "csrf_token": csrf(client)})


def new_rid(response):
    return int(response.headers["Location"].rsplit("/", 1)[-1])


def driver_days(app, rid):
    with app.app_context():
        return store.chauffeur_days_for(store.get_db(), rid)


def set_drivers(client, rid, *days):
    return client.post(f"/reservations/{rid}/chauffeur",
                       data={"driver_day": list(days), "csrf_token": csrf(client)})


def test_details_page_offers_chauffeur_days(client):
    login(client)
    html = client.get(f"/vehicles/V007?pickup={D(20)}&return={D(23)}").get_data(as_text=True)
    assert "Chauffeur" in html and "$150/day" in html
    for n in (20, 21, 22):  # one checkbox per day they have the car; not the return day
        assert f'value="{D(n)}"' in html
    assert f'name="driver_day" value="{D(23)}"' not in html
    assert "3 of 3 free" in html


def test_reserve_with_chauffeur(client, app):
    login(client)
    r = reserve_with_driver(client, "V007", D(20), D(23), D(20), D(22))
    rid = new_rid(r)
    b = booking(app, rid)
    assert (b["total_price"], b["chauffeur_total"]) == (42 * 3 + 300, 300)
    assert driver_days(app, rid) == [D(20), D(22)]
    html = client.get(f"/reservations/{rid}").get_data(as_text=True)
    assert "2 days × $150" in html and "3 days × $42" in html and f"${42 * 3 + 300}" in html
    assert "With chauffeur" in client.get("/reservations").get_data(as_text=True)


def test_reserve_without_chauffeur_unchanged(client, app):
    login(client)
    rid = new_rid(reserve(client, "V007", D(20), D(23)))
    assert (booking(app, rid)["total_price"], driver_days(app, rid)) == (126, [])


def test_drivers_are_limited_per_day(client, app):
    login(client)
    for vid in ("V001", "V003", "V007"):  # three chauffeur bookings on the same day...
        assert reserve_with_driver(client, vid, D(20), D(22), D(20)).status_code == 302
    with app.app_context():
        assert store.drivers_booked(store.get_db(), D(20)) == 3
        before = store.get_db().execute("SELECT COUNT(*) FROM reservations").fetchone()[0]
    html = client.get(f"/vehicles/V009?pickup={D(20)}&return={D(22)}").get_data(as_text=True)
    assert "no drivers left" in html and "disabled" in html
    # ...so a fourth is refused, and the car isn't booked either.
    r = reserve_with_driver(client, "V009", D(20), D(22), D(20))
    assert r.status_code == 302
    assert "No chauffeurs are free on" in client.get(r.headers["Location"]).get_data(as_text=True)
    with app.app_context():
        assert store.get_db().execute("SELECT COUNT(*) FROM reservations").fetchone()[0] == before
    # The next day still has drivers.
    assert reserve_with_driver(client, "V009", D(20), D(22), D(21)).status_code == 302


def test_cancelling_frees_the_driver(client, app):
    login(client)
    rid = new_rid(reserve_with_driver(client, "V007", D(20), D(22), D(20)))
    cancel(client, rid)
    with app.app_context():
        assert store.drivers_booked(store.get_db(), D(20)) == 0


def test_chauffeur_day_must_be_a_rental_day(client, app):
    login(client)
    r = reserve_with_driver(client, "V007", D(20), D(22), D(25))
    assert "only be booked on the days you have the car" in client.get(r.headers["Location"]).get_data(as_text=True)


def test_add_and_remove_chauffeur_later(client, app):
    rid = jane_crv(app)  # CR-V D(5)-D(9), $260, no chauffeur
    login(client)
    html = client.get(f"/reservations/{rid}").get_data(as_text=True)
    assert "Add a chauffeur" in html
    html = client.get(f"/reservations/{rid}/chauffeur").get_data(as_text=True)
    assert f"Chauffeur for R-{rid}" in html and html.count('name="driver_day" value=') == 4
    r = set_drivers(client, rid, D(6), D(7))
    assert r.status_code == 302
    assert "New total: $560 (was $260)" in client.get(r.headers["Location"]).get_data(as_text=True)
    assert driver_days(app, rid) == [D(6), D(7)]
    set_drivers(client, rid)  # untick everything
    assert (booking(app, rid)["total_price"], driver_days(app, rid)) == (260, [])


def test_chauffeur_page_rules(client, app):
    rid, camry = jane_crv(app), res_id_for(app, 1, "V001", D(0))
    login(client)
    r = set_drivers(client, rid)
    assert r.status_code == 400 and "No changes to save." in r.get_data(as_text=True)
    r = set_drivers(client, rid, D(30))
    assert r.status_code == 400 and "only be booked on the days you have the car" in r.get_data(as_text=True)
    # Within 24 hours of pickup it's locked, like changing dates.
    r = client.get(f"/reservations/{camry}/chauffeur")
    assert r.status_code == 302 and "up to 24 hours before pickup" in client.get(r.headers["Location"]).get_data(as_text=True)
    assert set_drivers(client, camry, D(1)).status_code == 302 and driver_days(app, camry) == []
    # Only your own bookings; staff use their own page.
    saras = res_id_for(app, 3, "V005", D(2))
    assert client.get(f"/reservations/{saras}/chauffeur").status_code == 404
    staff_login(client)
    assert client.get(f"/reservations/{rid}/chauffeur").status_code == 403


def test_changing_dates_keeps_chauffeur_days_that_still_fit(client, app):
    saras = res_id_for(app, 3, "V005", D(2))  # RAV4 D(2)-D(5) at $70 with a chauffeur on D(3)
    assert driver_days(app, saras) == [D(3)] and booking(app, saras)["total_price"] == 70 * 3 + 150
    login(client, "sara@example.com")
    assert "3 days × $70" in client.get(f"/reservations/{saras}/change").get_data(as_text=True)
    change_dates(client, saras, D(3), D(6))  # D(3) still inside
    assert (driver_days(app, saras), booking(app, saras)["total_price"]) == ([D(3)], 70 * 3 + 150)
    r = change_dates(client, saras, D(10), D(12))  # D(3) no longer inside
    html = client.get(r.headers["Location"]).get_data(as_text=True)
    assert "chauffeur on" in html and "was removed" in html
    assert (driver_days(app, saras), booking(app, saras)["total_price"]) == ([], 140)


def test_staff_set_chauffeur_days(client, app):
    rid = jane_crv(app)
    staff_login(client)
    html = client.get(f"/staff/reservations/{rid}").get_data(as_text=True)
    assert "Chauffeur days" in html and "Save chauffeur days" in html
    html = staff_post(client, rid, "chauffeur", driver_day=[D(5), D(8)]).get_data(as_text=True)
    assert "chauffeur days updated. New total: $560 (was $260)" in html
    assert driver_days(app, rid) == [D(5), D(8)]


def test_staff_chauffeur_keeps_past_days(client, app):
    michaels = res_id_for(app, 2, "V004", D(-1))  # BMW, out now, chauffeur D(0) and D(1)
    with app.app_context():  # give it a chauffeur yesterday too
        store.get_db().execute("INSERT INTO chauffeur_days VALUES (?, ?)", (michaels, D(-1)))
        store.get_db().commit()
    staff_login(client)
    html = staff_post(client, michaels, "chauffeur", driver_day=[D(0)]).get_data(as_text=True)
    assert "chauffeur days updated" in html
    assert driver_days(app, michaels) == [D(-1), D(0)]  # yesterday kept, tomorrow removed
    assert "already passed" in staff_post(client, rid := jane_crv(app), "chauffeur",
                                          driver_day=[D(-2)]).get_data(as_text=True)
    assert driver_days(app, rid) == []


def test_staff_date_change_drops_chauffeur_days_outside(client, app):
    saras = res_id_for(app, 3, "V005", D(2))
    staff_login(client)
    html = staff_post(client, saras, "dates", pickup=D(4), **{"return": D(6)}).get_data(as_text=True)
    assert "Chauffeur removed for" in html and driver_days(app, saras) == []
    assert booking(app, saras)["total_price"] == 140


def test_dashboard_shows_chauffeurs(client, app):
    staff_login(client)
    html = client.get("/staff/dashboard").get_data(as_text=True)
    assert "With chauffeur" in daily_report(html) and "1 of 3" in html  # Michael's BMW today
    html = client.get(f"/staff/dashboard?date={D(-1)}").get_data(as_text=True)
    assert "With chauffeur" not in daily_report(html)  # his chauffeur starts today


def test_preference_report_chauffeur_uptake(client, app):
    s = preferences(app, 30)["summary"]
    # In the last 30 days Michael's BMW (2 days) and Chris's CR-V (1 day) had a chauffeur.
    assert (s["with_driver"], s["driver_days"], s["chauffeur_revenue"]) == (2, 3, 450)
    staff_login(client)
    html = client.get("/staff/reports/preferences?days=30").get_data(as_text=True)
    assert "2 of 9 bookings (22%) added a chauffeur" in html
    csv_text = client.get("/staff/reports/preferences.csv?days=30").get_data(as_text=True)
    assert "Chauffeur,Bookings with a chauffeur,,,2,22.2,3,450" in csv_text


# ----------------------------------------------------------------- REP-01 daily report
def test_dashboard_shows_todays_rentals(client):
    login(client, "staff@example.com", "staff123", "staff")
    html = daily_report(client.get("/staff/dashboard").get_data(as_text=True))
    # Seed: rentals active today are Sara (CR-V), Michael (BMW), Jane (Camry pickup)
    for name in ["Sara Lee", "Michael Brown", "Jane Doe"]:
        assert name in html
    assert "Chris Park" not in html  # his rental ended 3 days ago


def test_dashboard_counts_are_accurate(app):
    with app.app_context():
        db = store.get_db()
        assert len(store.daily_rentals(db, D(0))) == 3
        s = store.fleet_stats(db, D(0))
        assert s == {"total": 10, "maintenance": 1, "rented": 3, "available": 6, "pickups": 1,
                     "drivers": 1, "driver_capacity": 3}  # Michael has a chauffeur today (UI-08)


def test_new_booking_appears_on_staff_dashboard(app, client):
    login(client)
    r = reserve(client, "V010", D(40), D(43))  # Jane books the F-150
    rid = r.headers["Location"].rsplit("/", 1)[-1]

    staff = app.test_client()
    login(staff, "staff@example.com", "staff123", "staff")
    # Shows up straight away under Recent bookings, with the days she chose...
    html = staff.get("/staff/dashboard").get_data(as_text=True)
    assert f"R-{rid}" in html and "Ford F-150" in html and D(40) in html and "(3 days)" in html
    # ...and in the daily report for each day of the rental.
    for n in (40, 41, 43):
        html = daily_report(staff.get(f"/staff/dashboard?date={D(n)}").get_data(as_text=True))
        assert "Ford F-150" in html and "Jane Doe" in html


def test_recent_bookings_newest_first(app):
    with app.app_context():
        ids = [r["id"] for r in store.recent_reservations(store.get_db())]
    assert ids == sorted(ids, reverse=True) and len(ids) == 8  # capped at 8


def test_dashboard_other_date(client):
    login(client, "staff@example.com", "staff123", "staff")
    html = daily_report(client.get(f"/staff/dashboard?date={D(-5)}").get_data(as_text=True))
    assert "Chris Park" in html and "Jane Doe" not in html
