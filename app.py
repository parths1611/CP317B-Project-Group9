"""Car Rental System — prototype (CP317B, Group 9).

Stories built so far:
  AUTH    Login / sign-up with customer and staff roles
  UI-01   Search Available Cars
  UI-02   View Car Details
  UI-03   Reserve a Car (with availability check, FR-10)
  UI-04   View Rental History (Sprint 2)
  UI-05   Manage Reservations: view and cancel (Sprint 2)
  UI-06   Modify Reservation: change dates (Sprint 3)
  UI-07   Profile & Account (Sprint 3)
  REP-01  Daily Rental Report (staff dashboard)
  REP-02  Vehicle Utilization Report (Sprint 2)
  REP-03  Customer Preference Report (Sprint 3)
  VEH-01  Manage Vehicles (Sprint 2)
  RES-01  Staff Reservation Management (Sprint 3)
  UI-08   Chauffeur Service (Sprint 3)

Run:  python app.py   then open http://127.0.0.1:5000
"""
import math
import os
import secrets
import sqlite3
from datetime import date, timedelta
from functools import wraps

from flask import (Flask, abort, flash, g, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

import db as store


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY", "dev-only-change-me"),
        DATABASE=os.path.join(app.root_path, "car_rental.db"),
    )
    if test_config:
        app.config.update(test_config)

    app.teardown_appcontext(store.close_db)
    with app.app_context():
        store.init_db()

    register_routes(app)
    return app


# ---------------------------------------------------------------------------
# Auth helpers (role-based access — NFR Security)
# ---------------------------------------------------------------------------
def login_required(role=None):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if g.user is None:
                return redirect(url_for("login", next=request.path))
            if role and g.user["role"] != role:
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorator


def parse_date(value):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def default_dates():
    """Tomorrow to three days later, used when the customer hasn't picked dates yet."""
    t = date.today()
    return (t + timedelta(days=1)).isoformat(), (t + timedelta(days=4)).isoformat()


def validate_dates(pickup_raw, return_raw):
    """Returns (pickup, return, error)."""
    pickup, ret = parse_date(pickup_raw), parse_date(return_raw)
    if not pickup or not ret:
        return None, None, "Please choose a pickup and return date."
    if pickup < date.today():
        return None, None, "Pickup date can't be in the past."
    if ret <= pickup:
        return None, None, "Return date must be after the pickup date."
    if (ret - pickup).days > 60:
        return None, None, "Rentals can be at most 60 days."
    return pickup, ret, None


def register_routes(app):

    @app.before_request
    def load_user():
        uid = session.get("user_id")
        g.user = None
        if uid is not None:
            g.user = store.get_db().execute(
                "SELECT id, name, email, role FROM users WHERE id = ?", (uid,)
            ).fetchone()
        # CSRF: every POST must echo the session's token.
        if request.method == "POST":
            token = session.get("csrf_token")
            if not token or not secrets.compare_digest(request.form.get("csrf_token", ""), token):
                abort(400, "Form expired. Please go back and try again.")

    @app.context_processor
    def inject_globals():
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_hex(16)
        return {"csrf_token": session["csrf_token"], "today": date.today(),
                "TYPES": store.TYPES, "CATEGORIES": store.CATEGORIES,
                "CHAUFFEUR_RATE": store.CHAUFFEUR_RATE, "CHAUFFEUR_DRIVERS": store.CHAUFFEUR_DRIVERS}

    @app.template_filter("pretty_date")
    def pretty_date(value):
        d = date.fromisoformat(value) if isinstance(value, str) else value
        # %-d isn't supported on Windows, so build the day number by hand.
        return f"{d:%b} {d.day}, {d.year}"

    @app.template_filter("long_date")
    def long_date(d):
        return f"{d:%A, %B} {d.day}, {d.year}"

    @app.template_filter("res_id")
    def res_id(value):
        return f"R-{value}"

    app.add_template_filter(store.short_day, "short_day")  # "Tue Dec 1" (UI-08)

    # ------------------------------------------------------------------ auth
    @app.route("/")
    def index():
        if g.user is None:
            return redirect(url_for("login"))
        return redirect(url_for("dashboard" if g.user["role"] == "staff" else "home"))

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            wanted_role = request.form.get("role", "customer")
            user = store.get_db().execute(
                "SELECT * FROM users WHERE email = ?", (email,)
            ).fetchone()
            if user is None or not check_password_hash(user["password_hash"], password):
                flash("Incorrect email or password.", "error")
            elif user["role"] != wanted_role:
                flash("This account can't sign in as "
                      + ("an employee." if wanted_role == "staff" else "a customer."), "error")
            else:
                session.clear()
                session["user_id"] = user["id"]
                nxt = request.args.get("next", "")
                if nxt.startswith("/") and not nxt.startswith("//"):
                    return redirect(nxt)
                return redirect(url_for("index"))
            return render_template("login.html", tab="login", email=email), 401
        return render_template("login.html", tab="login")

    @app.route("/signup", methods=["POST"])
    def signup():
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        error = None
        if not name or not email or not password:
            error = "All fields are required."
        elif "@" not in email or "." not in email.split("@")[-1]:
            error = "Please enter a valid email address."
        elif len(password) < 8:
            error = "Password must be at least 8 characters."
        if error is None:
            try:
                db = store.get_db()
                cur = db.execute(
                    "INSERT INTO users (name, email, password_hash, role) VALUES (?, ?, ?, 'customer')",
                    (name, email, generate_password_hash(password)),
                )
                db.commit()
            except sqlite3.IntegrityError:
                error = "An account with that email already exists."
        if error:
            flash(error, "error")
            return render_template("login.html", tab="signup", name=name, email=email), 400
        session.clear()
        session["user_id"] = cur.lastrowid
        flash(f"Welcome, {name}! Your account is ready.", "success")
        return redirect(url_for("home"))

    @app.route("/logout", methods=["POST"])
    def logout():
        session.clear()
        return redirect(url_for("login"))

    # ------------------------------------------------- UI-01 search (customer)
    @app.route("/home")
    @login_required("customer")
    def home():
        args = request.args
        default_pickup, default_return = default_dates()
        pickup_raw = args.get("pickup") or default_pickup
        return_raw = args.get("return") or default_return
        vtype = args.get("type") or None
        category = args.get("category") or None
        if vtype and vtype not in store.TYPES:
            vtype = None
        if category and category not in store.CATEGORIES:
            category = None

        pickup, ret, error = validate_dates(pickup_raw, return_raw)
        vehicles = []
        if error:
            flash(error, "error")
        else:
            vehicles = store.search_available(
                store.get_db(), pickup.isoformat(), ret.isoformat(), vtype, category)
        return render_template(
            "home.html", vehicles=vehicles, pickup=pickup_raw, ret=return_raw,
            vtype=vtype or "", category=category or "",
            days=(ret - pickup).days if not error else 0)

    # ------------------------------------------------ UI-02 details (customer)
    @app.route("/vehicles/<vehicle_id>")
    @login_required("customer")
    def vehicle_details(vehicle_id):
        db = store.get_db()
        v = db.execute("SELECT * FROM vehicles WHERE id = ?", (vehicle_id,)).fetchone()
        if v is None:
            abort(404)
        # The customer picks (or changes) their rental days right on this page.
        default_pickup, default_return = default_dates()
        pickup_raw = request.args.get("pickup") or default_pickup
        return_raw = request.args.get("return") or default_return
        pickup, ret, error = validate_dates(pickup_raw, return_raw)
        days = (ret - pickup).days if not error else 0
        available = (not error) and store.is_vehicle_available(
            db, vehicle_id, pickup.isoformat(), ret.isoformat())
        drivers = store.driver_options(db, pickup.isoformat(), ret.isoformat()) if available else []
        return render_template(
            "details.html", v=v, pickup=pickup, ret=ret, days=days,
            pickup_raw=pickup_raw, return_raw=return_raw,
            date_error=error, available=available, drivers=drivers,
            back=url_for("home", **{k: request.args[k] for k in ("pickup", "return")
                                     if k in request.args}))

    # ------------------------------------------------ UI-03 reserve (customer)
    @app.route("/vehicles/<vehicle_id>/reserve", methods=["POST"])
    @login_required("customer")
    def reserve(vehicle_id):
        pickup, ret, error = validate_dates(request.form.get("pickup"), request.form.get("return"))
        details = url_for("vehicle_details", vehicle_id=vehicle_id,
                          pickup=request.form.get("pickup"), **{"return": request.form.get("return")})
        if error:
            flash(error, "error")
            return redirect(details)
        try:
            rid = store.create_reservation(
                store.get_db(), g.user["id"], vehicle_id, pickup.isoformat(), ret.isoformat(),
                driver_days=request.form.getlist("driver_day"))
        except store.VehicleUnavailable:
            flash("Sorry, this vehicle was just booked for those dates. "
                  "Please choose different dates or another vehicle.", "error")
            return redirect(details)
        except store.DriverUnavailable as e:
            flash(str(e), "error")
            return redirect(details)
        return redirect(url_for("confirmation", reservation_id=rid))

    @app.route("/reservations/<int:reservation_id>")
    @login_required("customer")
    def confirmation(reservation_id):
        r = store.get_reservation(store.get_db(), reservation_id, g.user["id"])
        if r is None:  # missing, or someone else's booking (privacy)
            abort(404)
        return render_template("confirmation.html", r=r)

    # ------------------------------------- UI-05 manage reservations (customer)
    @app.route("/reservations")
    @login_required("customer")
    def my_reservations():
        current, past = store.my_reservations(store.get_db(), g.user["id"])
        return render_template("reservations.html", current=current, past=past)

    @app.route("/reservations/<int:reservation_id>/cancel", methods=["GET", "POST"])
    @login_required("customer")
    def cancel_reservation(reservation_id):
        db = store.get_db()
        r = store.get_reservation(db, reservation_id, g.user["id"])
        if r is None:
            abort(404)
        if request.method == "GET":
            # Ask before cancelling: the browser's confirm() pop-up isn't reliable everywhere.
            if not r["can_cancel"]:
                flash(store.cancel_block_reason(r), "error")
                return redirect(url_for("my_reservations"))
            return render_template("cancel.html", r=r)
        try:
            store.cancel_reservation(db, reservation_id, g.user["id"])
        except store.CannotCancel as e:
            flash(str(e), "error")
            return redirect(url_for("my_reservations"))
        flash(f"Reservation R-{reservation_id} has been cancelled.", "success")
        return redirect(url_for("my_reservations"))
      
    # --------------------------------------- UI-06 modify reservation (customer)
    @app.route("/reservations/<int:reservation_id>/change", methods=["GET", "POST"])
    @login_required("customer")
    def change_reservation(reservation_id):
        db = store.get_db()
        r = store.get_reservation(db, reservation_id, g.user["id"])
        if r is None:
            abort(404)
        if not r["can_change"]:
            flash(store.change_block_reason(r), "error")
            return redirect(url_for("my_reservations"))
        pickup_raw = request.form.get("pickup", r["pickup_date"])
        return_raw = request.form.get("return", r["return_date"])
        error = None
        if request.method == "POST":
            pickup, ret, error = validate_dates(pickup_raw, return_raw)
            if not error:
                try:
                    total, dropped = store.change_reservation_dates(
                        db, reservation_id, g.user["id"], pickup.isoformat(), ret.isoformat())
                    flash(f"Reservation R-{reservation_id} has been changed. "
                          f"New total: ${total} (was ${r['total_price']}).", "success")
                    if dropped:
                        flash("Your chauffeur on " + ", ".join(store.short_day(d) for d in dropped)
                              + " was removed because it's outside your new dates.", "warning")
                    return redirect(url_for("confirmation", reservation_id=reservation_id))
                except store.CannotChange as e:
                    error = str(e)
        return render_template("change.html", r=r, pickup=pickup_raw, ret=return_raw,
                               error=error), 400 if error else 200
  
    # ------------------------------------------ UI-08 chauffeur service (customer)
    @app.route("/reservations/<int:reservation_id>/chauffeur", methods=["GET", "POST"])
    @login_required("customer")
    def chauffeur(reservation_id):
        db = store.get_db()
        r = store.get_reservation(db, reservation_id, g.user["id"])
        if r is None:
            abort(404)
        if not r["can_change"]:
            flash("A chauffeur can only be added or removed up to 24 hours before pickup.", "error")
            return redirect(url_for("confirmation", reservation_id=reservation_id))
        chosen, error = r["driver_days"], None
        if request.method == "POST":
            chosen = request.form.getlist("driver_day")
            try:
                old, new = store.set_chauffeur_days(db, reservation_id, g.user["id"], chosen)
                flash(f"Chauffeur updated for R-{reservation_id}. New total: ${new} (was ${old}).", "success")
                return redirect(url_for("confirmation", reservation_id=reservation_id))
            except store.CannotChange as e:
                error = str(e)
        drivers = store.driver_options(db, r["pickup_date"], r["return_date"],
                                       ignore_id=reservation_id, chosen=chosen)
        return render_template("chauffeur.html", r=r, drivers=drivers, error=error), 400 if error else 200

    # ----------------------------------------- UI-04 rental history (customer)
    HISTORY_PER_PAGE = 10

    @app.route("/history")
    @login_required("customer")
    def rental_history():
        status = request.args.get("status")
        if status not in store.HISTORY_STATUSES:
            status = None
        rows = store.rental_history(store.get_db(), g.user["id"], date.today().isoformat())
        total_records = len(rows)
        if status:
            rows = [r for r in rows if r["rental_status"] == status]
        pages = max(1, math.ceil(len(rows) / HISTORY_PER_PAGE))
        page = min(max(request.args.get("page", 1, type=int), 1), pages)
        start = (page - 1) * HISTORY_PER_PAGE
        return render_template(
            "history.html", rows=rows[start:start + HISTORY_PER_PAGE], matched=len(rows),
            total_records=total_records, status=status, page=page, pages=pages)

    # ------------------------------------------- UI-07 profile & account (customer)
    def render_profile(form=None, errors=None, pw_errors=None):
        return render_template(
            "profile.html", form=form or {"name": g.user["name"], "email": g.user["email"]},
            errors=errors or {}, pw_errors=pw_errors or {},
            summary=store.account_summary(store.get_db(), g.user["id"], date.today().isoformat()),
        ), 400 if errors or pw_errors else 200

    @app.route("/profile", methods=["GET", "POST"])
    @login_required("customer")
    def profile():
        if request.method == "GET":
            return render_profile()
        db = store.get_db()
        data, errors = store.validate_profile(db, request.form, g.user["id"])
        if errors:
            return render_profile(form=data, errors=errors)
        store.update_profile(db, g.user["id"], data["name"], data["email"])
        flash("Your details have been updated.", "success")
        return redirect(url_for("profile"))

    @app.route("/profile/password", methods=["POST"])
    @login_required("customer")
    def change_password():
        errors = store.change_password(store.get_db(), g.user["id"], request.form)
        if errors:
            return render_profile(pw_errors=errors)
        flash("Your password has been changed. Use the new one next time you log in.", "success")
        return redirect(url_for("profile"))
  # ------------------------------------------------ REP-01 dashboard (staff)
    @app.route("/staff/dashboard")
    @login_required("staff")
    def dashboard():
        day = parse_date(request.args.get("date")) or date.today()
        db = store.get_db()
        rows = [dict(r, day_status=store.day_status(r, day.isoformat()))
                for r in store.daily_rentals(db, day.isoformat())]
        stats = store.fleet_stats(db, day.isoformat())
        recent = store.recent_reservations(db)
        return render_template("dashboard.html", day=day, rows=rows, stats=stats, recent=recent,
                               prev_day=day - timedelta(days=1), next_day=day + timedelta(days=1))

    # ------------------------------------- RES-01 manage reservations (staff)
    STAFF_RES_PER_PAGE = 20

    @app.route("/staff/reservations")
    @login_required("staff")
    def staff_reservations():
        q = (request.args.get("q") or "").strip()
        status = request.args.get("status")
        if status not in store.STAFF_RES_STATUSES:
            status = ""
        rows, counts = store.staff_reservations(store.get_db(), date.today().isoformat(), q, status)
        pages = max(1, math.ceil(len(rows) / STAFF_RES_PER_PAGE))
        page = min(max(request.args.get("page", 1, type=int), 1), pages)
        start = (page - 1) * STAFF_RES_PER_PAGE
        return render_template(
            "staff_reservations.html", rows=rows[start:start + STAFF_RES_PER_PAGE], matched=len(rows),
            counts=counts, q=q, status=status, page=page, pages=pages, STATUSES=store.STAFF_RES_STATUSES)

    @app.route("/staff/reservations/<int:reservation_id>")
    @login_required("staff")
    def staff_reservation(reservation_id):
        db = store.get_db()
        r = store.staff_get_reservation(db, reservation_id, date.today().isoformat())
        if r is None:
            abort(404)
        locked = store.staff_fix_block_reason(r)
        drivers = [] if locked else store.driver_options(
            db, r["pickup_date"], r["return_date"], ignore_id=reservation_id, chosen=r["driver_days"])
        return render_template("staff_reservation.html", r=r, locked=locked, drivers=drivers,
                               options=[] if locked else store.swap_options(db, r))

    def fix_booking(reservation_id, action):
        """Run one staff correction, flash the outcome, and go back to the booking."""
        try:
            flash(action(store.get_db(), reservation_id, date.today().isoformat()), "success")
        except store.CannotChange as e:
            flash(str(e), "error")
        return redirect(url_for("staff_reservation", reservation_id=reservation_id))

    @app.route("/staff/reservations/<int:reservation_id>/dates", methods=["POST"])
    @login_required("staff")
    def staff_change_dates(reservation_id):
        pickup, ret = parse_date(request.form.get("pickup")), parse_date(request.form.get("return"))

        def change(db, rid, today):
            if not pickup or not ret:
                raise store.CannotChange("Please choose a pickup and return date.")
            old, new, dropped = store.staff_change_dates(db, rid, pickup.isoformat(), ret.isoformat(), today)
            note = (" Chauffeur removed for " + ", ".join(store.short_day(d) for d in dropped) + "."
                    if dropped else "")
            return f"R-{rid} dates changed. New total: ${new} (was ${old}).{note}"
        return fix_booking(reservation_id, change)

    @app.route("/staff/reservations/<int:reservation_id>/vehicle", methods=["POST"])
    @login_required("staff")
    def staff_swap_vehicle(reservation_id):
        def swap(db, rid, today):
            name = store.staff_swap_vehicle(db, rid, request.form.get("vehicle_id", ""), today)
            return f"R-{rid} moved to the {name}. The customer keeps the price they booked at."
        return fix_booking(reservation_id, swap)

    @app.route("/staff/reservations/<int:reservation_id>/cancel", methods=["POST"])
    @login_required("staff")
    def staff_cancel(reservation_id):
        def cancel(db, rid, today):
            store.staff_cancel(db, rid, today)
            return f"R-{rid} has been cancelled and the car is free again for those dates."
        return fix_booking(reservation_id, cancel)

    @app.route("/staff/reservations/<int:reservation_id>/chauffeur", methods=["POST"])
    @login_required("staff")
    def staff_chauffeur(reservation_id):
        def set_days(db, rid, today):
            old, new = store.staff_set_chauffeur_days(db, rid, request.form.getlist("driver_day"), today)
            return f"R-{rid} chauffeur days updated. New total: ${new} (was ${old})."
        return fix_booking(reservation_id, set_days)



    # ------------------------------------- REP-02 vehicle utilization (staff)
    def report_days():
        days = request.values.get("days", 30, type=int)
        return days if days in store.REPORT_PERIODS else 30
  
    @app.route("/staff/reports")
    @login_required("staff")
    def reports():
        days = report_days()
        db = store.get_db()
        start, end = store.report_period(days, date.today())
        vehicles, by_type, summary = store.utilization_report(db, start, end)
        return render_template(
            "reports.html", days=days, vehicles=vehicles, by_type=by_type, summary=summary,
            start=date.fromisoformat(start), end=date.today(),
            returns=store.returns_to_log(db, date.today().isoformat()))
  
    @app.route("/staff/reports/returns/<int:reservation_id>", methods=["POST"])
    @login_required("staff")
    def log_return(reservation_id):
        km = request.form.get("km", type=int)
        try:
            store.record_return(store.get_db(), reservation_id, km, date.today().isoformat())
            flash(f"Logged {km:,} km for R-{reservation_id}. The odometer has been updated.", "success")
        except store.InvalidReturn as e:
            flash(f"R-{reservation_id}: {e}", "error")
        return redirect(url_for("reports", days=report_days()))
  
    @app.route("/staff/vehicles/<vehicle_id>/serviced", methods=["POST"])
    @login_required("staff")
    def mark_serviced(vehicle_id):
        was = store.mark_serviced(store.get_db(), vehicle_id)
        if was is None:
            abort(404)
        flash(f"{vehicle_id} marked as serviced. Its service counter is back to 0 km."
              + (" It's out of maintenance and back in customer search." if was == "Maintenance" else ""),
              "success")
        return redirect(url_for("reports", days=report_days(), _anchor=f"veh-{vehicle_id}"))

    # ------------------------------------ REP-03 customer preferences (staff)
    @app.route("/staff/reports/preferences")
    @login_required("staff")
    def preferences():
        days = report_days()
        start, end = store.report_period(days, date.today())
        report = store.preference_report(store.get_db(), start, end)
        return render_template("preferences.html", days=days, r=report,
                               start=date.fromisoformat(start), end=date.today())

    @app.route("/staff/reports/preferences.csv")
    @login_required("staff")
    def preferences_csv():
        days = report_days()
        start, end = store.report_period(days, date.today())
        report = store.preference_report(store.get_db(), start, end)
        filename = f"customer-preferences-last-{days}-days-{date.today().isoformat()}.csv"
        return app.response_class(
            store.preference_csv(report), mimetype="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'}) 
  
  # ------------------------------------------ VEH-01 manage vehicles (staff)
    @app.route("/staff/vehicles")
    @login_required("staff")
    def manage_vehicles():
        f = {k: (request.args.get(k) or "").strip() for k in ("q", "type", "category", "status")}
        db = store.get_db()
        vehicles = store.list_vehicles(db, f["q"], f["type"], f["category"], f["status"])
        return render_template("vehicles.html", vehicles=vehicles, f=f,
                               total=len(store.list_vehicles(db)), STATUSES=store.VEHICLE_STATUSES)

    @app.route("/staff/vehicles/new", methods=["GET", "POST"])
    @login_required("staff")
    def add_vehicle():
        data, errors = {"status": "Available"}, {}
        if request.method == "POST":
            data, errors = store.validate_vehicle(request.form, new=True)
            if not errors:
                vehicle_id = store.add_vehicle(store.get_db(), data)
                flash(f"{data['name']} added as {vehicle_id}. "
                      + ("Customers can now find it in search." if data["status"] == "Available"
                         else "It's hidden from customers until it's set to Available."), "success")
                return redirect(url_for("manage_vehicles"))
        return render_template("vehicle_form.html", v=data, errors=errors, new=True), 400 if errors else 200

    @app.route("/staff/vehicles/<vehicle_id>/edit", methods=["GET", "POST"])
    @login_required("staff")
    def edit_vehicle(vehicle_id):
        db = store.get_db()
        current = store.get_vehicle(db, vehicle_id)
        if current is None:
            abort(404)
        data, errors = dict(current), {}
        if request.method == "POST":
            data, errors = store.validate_vehicle(request.form, new=False)
            if not errors:
                store.update_vehicle(db, vehicle_id, data)
                flash(f"{vehicle_id} {data['name']} updated.", "success")
                return redirect(url_for("manage_vehicles"))
            data = dict(current, **data)  # keep the ID and mileage on screen
        return render_template("vehicle_form.html", v=data, errors=errors, new=False), 400 if errors else 200

    @app.route("/staff/vehicles/<vehicle_id>/status", methods=["POST"])
    @login_required("staff")
    def vehicle_status(vehicle_id):
        db = store.get_db()
        status = request.form.get("status")
        if status not in store.VEHICLE_STATUSES:
            abort(400, "Unknown vehicle status.")
        if not store.set_vehicle_status(db, vehicle_id, status):
            abort(404)
        if status == "Available":
            flash(f"{vehicle_id} is now Available and shows in customer search.", "success")
        else:
            flash(f"{vehicle_id} is now in Maintenance and hidden from customer search.", "success")
            upcoming = store.upcoming_bookings(db, vehicle_id, date.today().isoformat())
            if upcoming:
                flash(f"{vehicle_id} still has {upcoming} upcoming booking{'s' if upcoming != 1 else ''}. "
                      "Contact those customers if it won't be ready in time.", "warning")
        return redirect(url_for("manage_vehicles"))

      
    
    @app.errorhandler(403)
        
    def forbidden(_e):
        return render_template("error.html", code=403,
                               message="You don't have access to this page."), 403

    @app.errorhandler(404)
    def not_found(_e):
        return render_template("error.html", code=404, message="Page not found."), 404

    @app.errorhandler(400)
    def bad_request(e):
        return render_template("error.html", code=400, message=e.description), 400
    
if __name__ == "__main__":
    create_app().run(debug=True)
