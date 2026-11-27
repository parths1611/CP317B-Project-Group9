# Car Rental System
CP317B, Group 9 · Sprints 1–3

A working car rental website built with Python, Flask and SQLite. It's styled after the Milestone 2 wireframes.

## Get the code

You need **Python 3.10 or newer** (check with `python3 --version` on Mac, or `py --version` on Windows).

**Option A: Git (recommended).** In the VS Code terminal:

```bash
git clone https://github.com/parths1611/CP317B-Project-Group9.git
cd CP317B-Project-Group9
```

**Option B: ZIP.** On the GitHub page click **Code → Download ZIP**, unzip it, and open the `CP317B-Project-Group9-main` folder in VS Code (**File → Open Folder**).

All the commands below are run from inside that project folder, the one that contains `app.py`.

## Run it

**macOS / Linux**

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python app.py
```

**Windows (PowerShell)**

```powershell
py -m venv venv
venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```

If PowerShell says running scripts is disabled, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, answer `Y`, and try again.

Then open http://127.0.0.1:5000 in your browser. Stop the server with `Ctrl+C`.

**Mac: if the page shows "403 Forbidden" or won't load**, AirPlay Receiver is using port 5000. Stop the app and run it on port 5001 instead with `flask --app app run --port 5001`, then open http://127.0.0.1:5001.

The `venv` and `pip install` steps are only needed the first time. After that, just activate the environment (`source venv/bin/activate`, or `venv\Scripts\Activate.ps1` on Windows) and run `python app.py`.

- The database (`car_rental.db`) is created and filled with demo data the first time the app starts. It isn't stored on GitHub.
- **Delete `car_rental.db` before a demo**, and after pulling new code, to get the latest demo data. The demo rentals are dated around the day the database was created, so a fresh file puts rentals on "today" again. Stop the app first, then run `rm car_rental.db` (Mac) or `del car_rental.db` (Windows). It's rebuilt the next time you run the app.
- Older `car_rental.db` files are upgraded automatically when new columns are added, so the app won't crash on an old file.

## Get the latest version

- **Git:** in the project folder run `git pull`, then delete `car_rental.db` and run the app again.
- **ZIP:** download a new ZIP and use that folder. You'll need to redo the `venv` and `pip install` steps in the new folder.

## Logins

All demo accounts are created automatically. On the login page, use the button that matches the account's role.

| Role     | Name          | Email                | Password    | Login button              |
|----------|---------------|----------------------|-------------|---------------------------|
| Customer | Jane Doe      | customer@example.com | password123 | Login as Customer         |
| Customer | Michael Brown | michael@example.com  | password123 | Login as Customer         |
| Customer | Sara Lee      | sara@example.com     | password123 | Login as Customer         |
| Customer | Chris Park    | chris@example.com    | password123 | Login as Customer         |
| Staff    | J. Smith      | staff@example.com    | staff123    | Login as Employee (Staff) |

**Sign up:** the Sign Up tab creates a new *customer* account using any name, a valid email that isn't already registered, and a password of at least 8 characters. For example: `Test User` / `test@example.com` / `testpass123`. You're logged in straight away. Staff accounts can't be created through sign-up.

## What it should do

**As a customer** (log in as `customer@example.com`):

1. **Search:** you land on Search Cars. Pick pickup and return dates, and optionally a vehicle type and category, then click **Search Vehicles**. Only cars free for the whole period appear. The Volkswagen Golf doesn't appear because it's in maintenance (until staff mark it serviced).
2. **View details:** click **View Details** on a car to see its specs, daily price, and trip total.
3. **Choose your days:** in the "When do you need it?" box, change the pickup or return date and click **Check availability**. The total and availability update. If you change a date without checking, the Reserve button is disabled until you do.
4. **Reserve:** click **Reserve This Vehicle**. A confirmation page shows a reference number (e.g. `R-1007`), the dates, and the total.
5. **No double bookings:** open the same car for overlapping dates. It shows "Booked for these dates" and can't be reserved. Booking from the day the last rental ends is allowed.
6. **Rental History:** click **Rental History** in the top bar. Jane has two completed rentals, one cancelled rental (no charge shown) and today's Toyota Camry as Active. Use the status filter buttons to narrow the list. Upcoming bookings aren't listed here; they're under My Reservations.
7. **My Reservations:** click **My Reservations**. Today's Camry shows as Active ("Rental in progress", no Cancel button). The Honda CR-V is Upcoming with a **Cancel** button and its free-cancellation deadline. Click **Cancel** → **Yes, cancel reservation**. It moves to Past reservations as Cancelled, shows under Cancelled in Rental History, and the CR-V appears in Search again for those dates.
8. **Change dates:** on My Reservations, click **Change dates** on the Honda CR-V. Pick new dates; the new total updates as you go, at the $65/day rate the booking was made at. Click **Save new dates**: the booking page shows the new dates and total, and staff see it on the new days in the Daily Rental Report. Try moving it onto today, when Sara still has the CR-V, to see the "already booked" message. Today's Camry has no Change dates button, because pickup is less than 24 hours away.
9. **Chauffeur:** open any car's details page. Under **Chauffeur ($150/day)**, tick the days you want a driver; each day shows how many of the 3 drivers are still free, and the estimated total updates. Reserve it, and the booking shows the chauffeur days and cost. Upcoming bookings also have **Add a chauffeur** / **Change chauffeur** on their booking page (up to 24 hours before pickup). If you change a booking's dates, chauffeur days that no longer fit are removed and you're told. Once 3 bookings have a chauffeur on a day, that day shows "no drivers left".
10. **Profile:** click **Profile**. The top shows your booking count, upcoming bookings and total spent. Change your name or email and click **Save Details** (the new name shows in the top bar, and you log in with the new email from then on). Under **Change password**, enter `password123` as the current password and a new one of at least 8 characters, twice. Try a wrong current password or two different new passwords to see the error messages.

**As staff** (log out, then log in as `staff@example.com` with **Login as Employee (Staff)**):

1. **Daily Rental Report:** the dashboard shows every rental on today's date (pickups, returns, and cars out on rent) plus fleet counts. Use the ‹ › arrows or the date picker to view another day.
2. **Recent bookings:** the reservation you just made is at the top of this table, with the customer, car, rental days, and total. Click its pickup date to jump to that day's report. Cancelled bookings disappear from both the daily report and this table.
3. **Vehicle Utilization Report:** click **Reports**. Switch between the last 7, 30 and 90 days. Vehicles are sorted most-used first, with a utilization bar for each, and the by-type table below shows which kinds of car are used most. The Ford Explorer shows **Service due** (over 10,000 km since its last service), and the Camry and F-150 show **Service soon**.
4. **Log a return:** under **Returns to log**, enter the km driven for Chris Park's Ford Explorer (e.g. 380) and click **Save**. The Explorer's odometer goes up by 380, and customers see the new mileage on its details page. Then click **Mark serviced** on the Explorer; its "Since service" resets to 0 and the status changes to OK. Marking the Volkswagen Golf (In maintenance) as serviced also makes it Available again, so it shows up in customer search.
5. **Customer Preference Report:** on the Reports page, click the **Customer preferences** tab. It shows what customers book in the chosen period: the most booked type, category and car, bookings per day (or per week for 90 days), popularity by type and category, every car ranked by bookings (cars nobody booked are listed last), how long people rent for, and each customer's favourite type and category. Click **Export CSV** to download the same numbers for Excel.
6. **Manage Vehicles:** click **Vehicles**. Search for "toyota", or filter by type, category or availability. Click **+ Add Vehicle**, fill in e.g. Toyota Corolla / Sedan / Economy / $50 / 5 seats, and save. It gets the next ID (V011) and appears in customer search straight away. Leave a field empty to see the error messages.
7. **Maintenance:** click **Set to Maintenance** on the Honda CR-V. You get a warning that it still has upcoming bookings, and customers no longer see it in search (their existing bookings are kept). Click **Set Available** to bring it back. **Edit** a car to change its price; existing bookings keep their original total.
8. **Reservations:** click **Reservations** to see every booking, newest pickup first. Search by R-number (e.g. `R-1017`), customer name or email, or car, and filter by Upcoming, Active, Completed or Cancelled. Click **Manage** (or any R-number, also on the Dashboard) to open a booking. Staff can fix booking errors there:
   - **Change dates**, with no 24-hour limit. For a car that's already out, only the return date can change (early return or extension).
   - **Move to another car** that's free for the same dates. The customer keeps the price they booked at. Try it after putting the Honda CR-V into Maintenance: Jane's booking shows a warning, and you can move it to another car.
   - **Cancel** an upcoming booking at any time.

   - **Chauffeur days** can be added or removed too (days that have passed stay as they are).

   Double bookings are still blocked, and completed or cancelled bookings can't be changed.
9. **Chauffeurs:** the Daily Rental Report shows a **With chauffeur** badge on rentals that have a driver that day, and a **Chauffeurs** tile with how many of the 3 drivers are booked (Michael Brown's BMW has one today). The Customer Preference Report shows how many bookings added a chauffeur.

**Access rules:** customers can't open staff pages and staff can't open customer pages (you get a 403 page). A customer can't view another customer's reservation.

## Run the tests

With the virtual environment active:

```bash
python -m pytest -v
```

There are 197 tests, and each one is tagged with the story it checks.

## Stories → code

| Story | What works | Where |
|-------|------------|-------|
| Login / Sign up | Customer and staff login, customer sign-up, hashed passwords, role-based page access, CSRF protection on forms | `app.py` → `login`, `signup`, `login_required` |
| UI-01 Search Available Cars | Search by dates, type and category. Cars in maintenance or already booked for those dates are hidden | `db.py` → `search_available`; `templates/home.html` |
| UI-02 View Car Details | Specs, daily price, a "When do you need it?" date picker, trip total for the chosen days, live availability badge | `app.py` → `vehicle_details`; `templates/details.html` |
| UI-03 Reserve a Car | Books the car and shows a confirmation with a reference number. Overlapping bookings are blocked | `db.py` → `is_vehicle_available`, `create_reservation` |
| UI-04 View Rental History *(Sprint 2)* | Customers see their current and past rentals (vehicle, dates, duration, total, status), filter by Active / Completed / Cancelled, 10 per page. Only their own rentals are shown | `db.py` → `rental_history`, `rental_status`; `app.py` → `rental_history`; `templates/history.html` |
| UI-05 Manage Reservations *(Sprint 2)* | My Reservations lists upcoming and active bookings plus recent past ones. Customers can view each booking and cancel it up to 24 hours before pickup (cars are collected at 10:00), with an "are you sure?" step. Cancelling frees the car in search and removes it from the staff dashboard | `db.py` → `my_reservations`, `cancel_reservation`, `cancel_block_reason`; `app.py` → `my_reservations`, `cancel_reservation`; `templates/reservations.html`, `cancel.html` |
| REP-02 Vehicle Utilization Report *(Sprint 2)* | Staff see each vehicle's rentals, days rented and utilization % for the last 7, 30 or 90 days (plus a by-type summary), km driven, odometer, km since last service, and a maintenance status (OK, Service soon, Service due, In maintenance). Staff log the km driven when a car comes back, which updates its odometer, and can mark a car as serviced (a car in Maintenance then goes back to Available) | `db.py` → `utilization_report`, `returns_to_log`, `record_return`, `mark_serviced`; `app.py` → `reports`, `log_return`, `mark_serviced`; `templates/reports.html` |
| VEH-01 Manage Vehicles *(Sprint 2)* | Staff see the whole fleet with search (name, type, ID) and type/category/availability filters, add vehicles (the next ID like V011 is assigned automatically), edit details and price, and switch a car between Available and Maintenance. Maintenance cars are hidden from customer search; staff get a warning if the car still has upcoming bookings. Price changes only affect new bookings | `db.py` → `list_vehicles`, `validate_vehicle`, `add_vehicle`, `update_vehicle`, `set_vehicle_status`; `app.py` → `manage_vehicles`, `add_vehicle`, `edit_vehicle`, `vehicle_status`; `templates/vehicles.html`, `vehicle_form.html` |
| UI-06 Modify Reservation *(Sprint 3)* | Customers change the dates of an upcoming booking up to 24 hours before pickup (the same rule as cancelling). Same car, at the daily rate it was booked at; the total follows the new length and updates live as dates are picked. The double-booking check ignores the booking itself, so it can be shifted or extended into its own old dates. Blocked if the car is in maintenance or booked by someone else | `db.py` → `change_reservation_dates`, `change_block_reason`; `app.py` → `change_reservation`; `templates/change.html` |
| UI-07 Profile & Account *(Sprint 3)* | Customers see their booking count, upcoming bookings and total spent, update their name and email (checked for format and duplicates), and change their password (current password required, at least 8 characters, typed twice) | `db.py` → `validate_profile`, `update_profile`, `change_password`, `account_summary`; `app.py` → `profile`, `change_password`; `templates/profile.html` |
| REP-03 Customer Preference Report *(Sprint 3)* | Staff see the most booked types, categories and vehicles for the last 7, 30 or 90 days, bookings over time, rental lengths, each customer's favourite type and category, and the cancellation and repeat-customer rates. Export CSV downloads it for Excel | `db.py` → `preference_report`, `preference_csv`; `app.py` → `preferences`, `preferences_csv`; `templates/preferences.html`, `_report_head.html` |
| RES-01 Staff Reservation Management *(Sprint 3)* | Staff see every booking with search (R-number, customer, email, car), status filters with counts and paging, and open any booking to correct errors: change its dates (no 24-hour limit; only the return date once the car is out), move it to another free car at the same price, or cancel an upcoming booking. Double bookings stay blocked. Dashboard and report R-numbers link to the booking | `db.py` → `staff_reservations`, `staff_change_dates`, `staff_swap_vehicle`, `staff_cancel`, `clashes`; `app.py` → `staff_reservations`, `staff_reservation`, `staff_change_dates`, `staff_swap_vehicle`, `staff_cancel`; `templates/staff_reservations.html`, `staff_reservation.html` |
| UI-08 Chauffeur Service *(Sprint 3, new)* | Customers add a chauffeur ($150/day) to any day of a rental when booking or later (up to 24 hours before pickup). Only 3 drivers per day: a full day can't be picked, checked in the same locked transaction as the car. Cancelling frees the driver; changing dates keeps chauffeur days that still fit. Staff see chauffeurs on the Daily Rental Report and can fix them on the booking page; REP-03 shows chauffeur uptake | `db.py` → `check_driver_days`, `driver_options`, `set_chauffeur_days`, `staff_set_chauffeur_days`, `create_reservation`; `app.py` → `chauffeur`, `staff_chauffeur`, `reserve`; `templates/chauffeur.html`, `_chauffeur_days.html` |
| REP-01 Daily Rental Report | Staff pick any date to see every rental that day plus fleet stats. A Recent bookings panel shows new reservations (with their rental days) as soon as they're made | `db.py` → `daily_rentals`, `fleet_stats`; `templates/dashboard.html` |


## Design notes worth mentioning in the report

- **Double-booking prevention (FR-10):** two rentals overlap when `existing.pickup < new.return AND existing.return > new.pickup`. Same-day turnaround is allowed, so a car returned on the 15th can be picked up again on the 15th. The check and the insert run inside one `BEGIN IMMEDIATE` transaction, so two people booking the same car at the same moment can't both succeed.
- **Privacy:** customers can only open their own reservations. Anyone else's returns a 404.
- **Accessibility:** every status badge shows text and never relies on colour alone. The app also has form labels, a skip link, visible focus outlines, and a layout that works on mobile.
- **Seed data is relative to today**, so the staff dashboard always has rentals to show during a demo.

## Project layout

```
app.py              routes, auth, validation
db.py               schema, seed data, availability + report queries
templates/          Jinja HTML pages
static/style.css    styling (matches wireframes)
tests/test_app.py   pytest suite
screenshots/        screenshots for the sprint reports
requirements.txt    Python packages (Flask, pytest)
```
