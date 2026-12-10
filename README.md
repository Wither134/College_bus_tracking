# College Bus Tracking and Notification System

A full-stack web application built with **Python Flask**, **SQLite**, **HTML5/CSS3/JavaScript**, and **Leaflet.js (OpenStreetMap)** to help students track their assigned college buses in real time, allow drivers to share live GPS coordinates during trips, and enable administrators to manage buses, routes, users, and campus transport notifications.

---

## Objectives

1. Eliminate uncertainty and waiting time for college students by providing live bus location and estimated arrival updates.
2. Give drivers a simple one-click interface to start/end trips and broadcast browser GPS coordinates.
3. Provide transport administrators with a centralized dashboard to manage buses, routes, student/driver assignments, and announcements.
4. Implement secure role-based authentication, password hashing, CSRF protection, and parameterized SQLite queries.

---

## Features

### Public & Authentication
- **Responsive Landing Page** with Student, Admin, and Driver login portals.
- **Role-Based Login Pages** with password visibility toggle, Werkzeug password hashing, session cookies, and CSRF protection.
- **Role Isolation**: Students, Drivers, and Admins are strictly restricted to their own dashboards and APIs.

### Student Dashboard
- View assigned **Bus Number**, **Route**, **Estimated Next Arrival**, and **Trip Status**.
- **Interactive Leaflet.js Map** showing route stops, route polyline, and live bus marker (auto-refreshes every 6 seconds; demonstration coordinates are clearly labeled until live GPS is shared).
- **Notifications Center** with unread badge count, timestamps, and **Mark as Read / Mark All Read** actions.
- **My Profile** view with student contact and bus/stop assignment details.

### Driver Dashboard
- View assigned bus and route details.
- **Start Trip / End Trip** controls that update trip status (`Active` / `Completed`), bus status, and notify assigned students.
- **Live Browser GPS Tracking** via the HTML5 Geolocation API (`navigator.geolocation`), sending coordinates every 10 seconds during active trips and handling permission denial/errors gracefully.
- **Proximity Alert**: Automatically notifies students when the bus approaches within 500 meters of their assigned stop coordinates.

### Admin Dashboard
- Summary metrics: **Total Buses**, **Total Routes**, **Total Students**, **Total Drivers**.
- **Manage Buses**: Add, edit, delete, search, and filter buses by status (`Active`, `Available`, `Inactive`).
- **Manage Routes**: Add, edit, delete routes and stop sequences.
- **Manage Users**: Create, edit, delete students and drivers, and assign them to buses and stops.
- **View Live Fleet Locations**: Interactive map displaying all tracked buses.
- **Notifications**: Send broadcast or bus-specific announcements to students.
- **Reports**: View active and completed trip history.

---

## Technologies Used

- **Backend**: Python 3, Flask 3.1.3, Werkzeug 3.1.9
- **Database**: SQLite3 (`college_bus.db`)
- **Frontend**: HTML5, CSS3, Vanilla JavaScript (ES6+)
- **Maps & Tiles**: Leaflet.js 1.9.4 + OpenStreetMap
- **Icons**: Font Awesome 6.5.1

---

## Software Requirements

- Python 3.10 or higher
- pip (Python package manager)
- A modern web browser (Chrome, Edge, Firefox, or Safari) with JavaScript enabled (and Location permission enabled for Driver GPS testing)

---

## Installation & Running Instructions

1. **Navigate to the project folder:**
   ```bash
   cd College_bus_tracking
   ```

2. **Activate the virtual environment** (or create one if setting up fresh):
   - Windows (PowerShell):
     ```powershell
     .\venv\Scripts\Activate.ps1
     ```
   - macOS/Linux:
     ```bash
     source venv/bin/activate
     ```

3. **Install dependencies** (if not already installed):
   ```bash
   pip install -r requirements.txt
   ```

4. **Initialize / migrate the SQLite database:**
   ```bash
   python db.py
   ```

5. **Run the application:**
   ```bash
   python app.py
   ```

6. Open your browser and visit: `http://127.0.0.1:5000`

> **Environment Variables (Optional):** Copy `.env.example` to `.env` and set `FLASK_SECRET_KEY` and `FLASK_DEBUG=False` for production deployment.

---

## Demonstration Login Credentials

| Role | Username | Password | Assigned Details |
| :--- | :--- | :--- | :--- |
| **Admin** | `admin` | `admin123` | Full system management |
| **Student** | `student1` | `student123` | Bus `B1` — Central Route (MG Road Junction) |
| **Student** | `student2` | `student123` | Bus `B2` — North Route (RT Nagar) |
| **Driver** | `driver1` | `driver123` | Bus `B1` — Central Route |
| **Driver** | `driver2` | `driver123` | Bus `B2` — North Route |

---

## Database Structure (`college_bus.db`)

1. **`users`**: Stores user accounts (`id`, `username`, `password` hash, `role`, `full_name`, `email`, `phone`, `created_at`).
2. **`routes`**: Stores route definitions (`id`, `route_name`, `start_point`, `end_point`, `stops` JSON, `estimated_duration_min`).
3. **`buses`**: Stores fleet vehicles (`id`, `bus_number`, `capacity`, `route_id`, `status`).
4. **`driver_assignments`**: Maps each driver (`driver_id`) to a bus (`bus_id`).
5. **`student_assignments`**: Maps each student (`student_id`) to a bus (`bus_id`) and stop (`stop_name`, `stop_lat`, `stop_lng`).
6. **`trips`**: Records trip lifecycle (`id`, `bus_id`, `driver_id`, `status`, `started_at`, `ended_at`).
7. **`bus_locations`**: Stores GPS coordinates (`id`, `bus_id`, `trip_id`, `latitude`, `longitude`, `speed`, `is_demo`, `recorded_at`).
8. **`notifications`**: Stores system/admin/trip notifications (`id`, `title`, `message`, `type`, `bus_id`, `sender_id`, `created_at`).
9. **`notification_reads`**: Tracks per-user read status (`notification_id`, `user_id`, `read_at`).

---

## Viva Preparation: Key Files & Functions

- **`db.py`**:
  - `get_db_connection()`: Opens a SQLite connection with `row_factory = sqlite3.Row` and foreign key enforcement (`PRAGMA foreign_keys = ON`).
  - `init_db()`: Creates all 9 tables, safely migrates existing schemas using `_ensure_column()`, and calls `_seed_demo_data()` to insert hashed demo accounts and sample routes/buses.
- **`app.py`**:
  - `csrf_protect()` / `get_csrf_token()`: Generates per-session CSRF tokens and validates them on every `POST`/`PUT`/`DELETE` request.
  - `login_required` & `role_required(*roles)`: Python decorators enforcing session authentication and role-based access control.
  - `haversine_km()`: Calculates great-circle distance between the bus GPS coordinates and a student's stop coordinates for ETA and proximity alerts.
  - `api_driver_start_trip()`, `api_driver_update_location()`, `api_driver_end_trip()`: REST endpoints powering driver trip lifecycle and real-time GPS updates.
  - `api_student_bus_status()` & `api_admin_locations()`: JSON endpoints polled by Leaflet.js maps on the Student and Admin dashboards.
- **`static/js/driver.js`**: Uses the browser `navigator.geolocation` API to capture live coordinates and send them to Flask via `fetch()`.
- **`static/js/student.js` & `static/js/admin.js`**: Render OpenStreetMap maps with Leaflet.js, draw route polylines, and poll backend APIs for live marker updates.

---

## Screenshots

- **Homepage**: Hero banner with yellow college bus illustration, 3 role login cards, and About section.
- **Login Portal**: Campus background with centered card and password visibility toggle.
- **Student Dashboard**: Summary cards, live Leaflet map, and notifications panel.
- **Admin Dashboard**: Fleet metrics, bus/route/user management modals, and live fleet map.
- **Driver Dashboard**: Trip status controls, GPS sharing button, and current location map.

---

## Future Enhancements

- WebSocket (`Flask-SocketIO`) push updates instead of HTTP polling for sub-second latency.
- SMS / Email / Push notifications for parents and students.
- Automated stop coordinate picker on the Admin route creation map.
- Attendance & boarding verification via student ID QR codes.

