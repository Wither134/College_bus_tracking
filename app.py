from datetime import timedelta
from functools import wraps
import json
import math
import os
import secrets
from flask import (
    Flask,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from db import get_db_connection, init_db


def _load_local_env(env_path=".env"):
    """Load key=value pairs from .env if present without requiring python-dotenv."""
    if not os.path.exists(env_path):
        return
    with open(env_path, "r", encoding="utf-8") as fh:
        for raw_line in fh:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_local_env()

app = Flask(__name__)
app.secret_key = os.environ.get(
    "FLASK_SECRET_KEY", "college-bus-dev-secret-key-change-in-prod"
)
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
)

# Ensure database tables and migrations exist on startup
init_db()


# ---------------------------------------------------------------------------
# Security Helpers (CSRF + Role-Based Access Control)
# ---------------------------------------------------------------------------

def get_csrf_token():
    """Return or generate a per-session CSRF token."""
    if "_csrf_token" not in session:
        session["_csrf_token"] = secrets.token_hex(24)
    return session["_csrf_token"]


app.jinja_env.globals["csrf_token"] = get_csrf_token


def _verify_csrf():
    """Validate CSRF token for state-changing POST/PUT/DELETE requests."""
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        session_token = session.get("_csrf_token")
        sent_token = (
            request.form.get("csrf_token")
            or request.headers.get("X-CSRFToken")
            or (request.get_json(silent=True) or {}).get("csrf_token")
        )
        if not session_token or not sent_token or not secrets.compare_digest(
            str(session_token), str(sent_token)
        ):
            if request.path.startswith("/api/"):
                return jsonify({"error": "Invalid or missing CSRF token."}), 403
            abort(403, description="Invalid or missing CSRF token.")
    return None


@app.before_request
def csrf_protect():
    return _verify_csrf()


def login_required(view):
    """Require an authenticated user in the session."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            if request.path.startswith("/api/"):
                return jsonify({"error": "Authentication required."}), 401
            flash("Please log in to continue.", "warning")
            return redirect(url_for("home"))
        return view(*args, **kwargs)
    return wrapped


def role_required(*allowed_roles):
    """Restrict access to users whose session role matches allowed_roles."""
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if "user_id" not in session:
                if request.path.startswith("/api/"):
                    return jsonify({"error": "Authentication required."}), 401
                flash("Please log in to continue.", "warning")
                return redirect(url_for("home"))
            if session.get("role") not in allowed_roles:
                if request.path.startswith("/api/"):
                    return jsonify({"error": "Access denied for your role."}), 403
                flash("Access denied: you cannot view another role's dashboard.", "danger")
                return redirect(url_for("dashboard"))
            return view(*args, **kwargs)
        return wrapped
    return decorator


def haversine_km(lat1, lng1, lat2, lng2):
    """Calculate great-circle distance in kilometers between two coordinates."""
    r = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)
    a = (
        math.sin(d_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    )
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _parse_stops(raw_stops):
    """Parse JSON stops list safely; fallback to comma-separated stop names."""
    if not raw_stops:
        return []
    try:
        parsed = json.loads(raw_stops)
        if isinstance(parsed, list):
            return parsed
    except (ValueError, TypeError):
        pass
    return [{"name": s.strip(), "lat": None, "lng": None} for s in str(raw_stops).split(",") if s.strip()]


# ---------------------------------------------------------------------------
# Public & Authentication Routes
# ---------------------------------------------------------------------------

@app.route("/")
def home():
    return render_template("index.html")


@app.route("/login/<role>", methods=["GET", "POST"])
def login(role):
    if role not in ("student", "admin", "driver"):
        abort(404)

    if session.get("user_id") and session.get("role") == role:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        if not username or not password:
            flash("Please enter both username and password.", "danger")
            return render_template("login.html", role=role)

        conn = get_db_connection()
        user = conn.execute(
            "SELECT * FROM users WHERE username = ? AND role = ?",
            (username, role),
        ).fetchone()
        conn.close()

        if user and check_password_hash(user["password"], password):
            session.permanent = True
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            session["role"] = user["role"]
            session["full_name"] = user["full_name"] or user["username"]
            return redirect(url_for("dashboard"))

        flash("Invalid username or password for this portal.", "danger")

    return render_template("login.html", role=role)


@app.route("/dashboard")
@login_required
def dashboard():
    role = session.get("role")
    if role == "student":
        return redirect(url_for("student_dashboard"))
    if role == "admin":
        return redirect(url_for("admin_dashboard"))
    if role == "driver":
        return redirect(url_for("driver_dashboard"))
    session.clear()
    return redirect(url_for("home"))


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out successfully.", "info")
    return redirect(url_for("home"))


# ---------------------------------------------------------------------------
# Student Dashboard & APIs
# ---------------------------------------------------------------------------

def _get_student_context(conn, user_id):
    """Fetch assigned bus, route, driver, latest location, and notifications for a student."""
    student = conn.execute(
        "SELECT id, username, full_name, email, phone, created_at FROM users WHERE id = ?",
        (user_id,),
    ).fetchone()

    assignment = conn.execute(
        """
        SELECT
            sa.stop_name, sa.stop_lat, sa.stop_lng,
            b.id AS bus_id, b.bus_number, b.capacity, b.status AS bus_status,
            r.id AS route_id, r.route_name, r.start_point, r.end_point,
            r.stops, r.estimated_duration_min,
            d.full_name AS driver_name, d.phone AS driver_phone
        FROM student_assignments sa
        JOIN buses b ON sa.bus_id = b.id
        LEFT JOIN routes r ON b.route_id = r.id
        LEFT JOIN driver_assignments da ON da.bus_id = b.id
        LEFT JOIN users d ON da.driver_id = d.id
        WHERE sa.student_id = ?
        """,
        (user_id,),
    ).fetchone()

    bus_id = assignment["bus_id"] if assignment else None

    latest_location = None
    active_trip = None
    if bus_id:
        latest_location = conn.execute(
            """
            SELECT latitude, longitude, speed, is_demo, recorded_at
            FROM bus_locations
            WHERE bus_id = ?
            ORDER BY id DESC LIMIT 1
            """,
            (bus_id,),
        ).fetchone()
        active_trip = conn.execute(
            """
            SELECT id, status, started_at
            FROM trips
            WHERE bus_id = ? AND status = 'Active'
            ORDER BY id DESC LIMIT 1
            """,
            (bus_id,),
        ).fetchone()

    notifications = conn.execute(
        """
        SELECT n.id, n.title, n.message, n.type, n.bus_id, n.created_at,
               CASE WHEN nr.id IS NOT NULL THEN 1 ELSE 0 END AS is_read
        FROM notifications n
        LEFT JOIN notification_reads nr
            ON nr.notification_id = n.id AND nr.user_id = ?
        WHERE n.bus_id IS NULL OR n.bus_id = ?
        ORDER BY n.id DESC
        LIMIT 30
        """,
        (user_id, bus_id),
    ).fetchall()

    unread_count = sum(1 for n in notifications if not n["is_read"])

    return {
        "student": student,
        "assignment": assignment,
        "stops": _parse_stops(assignment["stops"]) if assignment else [],
        "latest_location": latest_location,
        "active_trip": active_trip,
        "notifications": notifications,
        "unread_count": unread_count,
    }


@app.route("/student/dashboard")
@role_required("student")
def student_dashboard():
    conn = get_db_connection()
    ctx = _get_student_context(conn, session["user_id"])
    conn.close()
    return render_template("student_dashboard.html", **ctx)


@app.route("/api/student/bus-status")
@role_required("student")
def api_student_bus_status():
    conn = get_db_connection()
    ctx = _get_student_context(conn, session["user_id"])
    conn.close()

    assignment = ctx["assignment"]
    if not assignment:
        return jsonify({"assigned": False, "unread_count": ctx["unread_count"]})

    loc = ctx["latest_location"]
    trip = ctx["active_trip"]
    eta_text = "Scheduled"
    distance_km = None

    if trip and loc and not loc["is_demo"] and assignment["stop_lat"] and assignment["stop_lng"]:
        distance_km = round(
            haversine_km(
                loc["latitude"],
                loc["longitude"],
                assignment["stop_lat"],
                assignment["stop_lng"],
            ),
            2,
        )
        if distance_km <= 0.35:
            eta_text = "Arriving Now"
        else:
            speed_kmh = loc["speed"] if loc["speed"] and loc["speed"] > 5 else 25.0
            mins = max(1, round((distance_km / speed_kmh) * 60))
            eta_text = f"~{mins} min ({distance_km} km)"
    elif trip:
        eta_text = "On Route (Awaiting GPS)" if (not loc or loc["is_demo"]) else "On Route"
    elif assignment["bus_status"] == "Inactive":
        eta_text = "Inactive"
    else:
        eta_text = f"{assignment['estimated_duration_min'] or 30} min route"

    return jsonify(
        {
            "assigned": True,
            "bus_id": assignment["bus_id"],
            "bus_number": assignment["bus_number"],
            "bus_status": assignment["bus_status"],
            "route_name": assignment["route_name"] or "Unassigned",
            "stop_name": assignment["stop_name"] or "Not specified",
            "stop_lat": assignment["stop_lat"],
            "stop_lng": assignment["stop_lng"],
            "stops": ctx["stops"],
            "trip_active": bool(trip),
            "eta_text": eta_text,
            "distance_km": distance_km,
            "location": {
                "latitude": loc["latitude"],
                "longitude": loc["longitude"],
                "speed": loc["speed"],
                "is_demo": bool(loc["is_demo"]),
                "recorded_at": loc["recorded_at"],
            }
            if loc
            else None,
            "unread_count": ctx["unread_count"],
        }
    )


# ---------------------------------------------------------------------------
# Notifications API (Student & Admin)
# ---------------------------------------------------------------------------

@app.route("/api/notifications")
@login_required
def api_notifications():
    conn = get_db_connection()
    user_id = session["user_id"]
    role = session["role"]

    if role == "student":
        row = conn.execute(
            "SELECT bus_id FROM student_assignments WHERE student_id = ?", (user_id,)
        ).fetchone()
        bus_id = row["bus_id"] if row else None
        rows = conn.execute(
            """
            SELECT n.id, n.title, n.message, n.type, n.bus_id, n.created_at,
                   CASE WHEN nr.id IS NOT NULL THEN 1 ELSE 0 END AS is_read
            FROM notifications n
            LEFT JOIN notification_reads nr
                ON nr.notification_id = n.id AND nr.user_id = ?
            WHERE n.bus_id IS NULL OR n.bus_id = ?
            ORDER BY n.id DESC LIMIT 30
            """,
            (user_id, bus_id),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT n.id, n.title, n.message, n.type, n.bus_id, n.created_at,
                   b.bus_number, 1 AS is_read
            FROM notifications n
            LEFT JOIN buses b ON n.bus_id = b.id
            ORDER BY n.id DESC LIMIT 50
            """
        ).fetchall()

    conn.close()
    items = [dict(r) for r in rows]
    unread_count = sum(1 for item in items if not item["is_read"])
    return jsonify({"notifications": items, "unread_count": unread_count})


@app.route("/api/notifications/<int:notif_id>/read", methods=["POST"])
@login_required
def api_mark_notification_read(notif_id):
    conn = get_db_connection()
    conn.execute(
        "INSERT OR IGNORE INTO notification_reads (notification_id, user_id) VALUES (?, ?)",
        (notif_id, session["user_id"]),
    )
    conn.commit()
    conn.close()
    return jsonify({"success": True})


@app.route("/api/notifications/read-all", methods=["POST"])
@role_required("student")
def api_mark_all_notifications_read():
    conn = get_db_connection()
    user_id = session["user_id"]
    row = conn.execute(
        "SELECT bus_id FROM student_assignments WHERE student_id = ?", (user_id,)
    ).fetchone()
    bus_id = row["bus_id"] if row else None
    notif_ids = conn.execute(
        "SELECT id FROM notifications WHERE bus_id IS NULL OR bus_id = ?",
        (bus_id,),
    ).fetchall()
    for n in notif_ids:
        conn.execute(
            "INSERT OR IGNORE INTO notification_reads (notification_id, user_id) VALUES (?, ?)",
            (n["id"], user_id),
        )
    conn.commit()
    conn.close()
    return jsonify({"success": True})


# ---------------------------------------------------------------------------
# Driver Dashboard & APIs
# ---------------------------------------------------------------------------

@app.route("/driver/dashboard")
@role_required("driver")
def driver_dashboard():
    conn = get_db_connection()
    user_id = session["user_id"]
    driver = conn.execute(
        "SELECT id, username, full_name, email, phone, created_at FROM users WHERE id = ?",
        (user_id,),
    ).fetchone()

    assignment = conn.execute(
        """
        SELECT
            b.id AS bus_id, b.bus_number, b.capacity, b.status AS bus_status,
            r.id AS route_id, r.route_name, r.start_point, r.end_point,
            r.stops, r.estimated_duration_min
        FROM driver_assignments da
        JOIN buses b ON da.bus_id = b.id
        LEFT JOIN routes r ON b.route_id = r.id
        WHERE da.driver_id = ?
        """,
        (user_id,),
    ).fetchone()

    active_trip = None
    latest_location = None
    recent_trips = []
    if assignment:
        bus_id = assignment["bus_id"]
        active_trip = conn.execute(
            "SELECT * FROM trips WHERE bus_id = ? AND status = 'Active' ORDER BY id DESC LIMIT 1",
            (bus_id,),
        ).fetchone()
        latest_location = conn.execute(
            "SELECT * FROM bus_locations WHERE bus_id = ? ORDER BY id DESC LIMIT 1",
            (bus_id,),
        ).fetchone()
        recent_trips = conn.execute(
            "SELECT * FROM trips WHERE driver_id = ? ORDER BY id DESC LIMIT 10",
            (user_id,),
        ).fetchall()

    conn.close()
    return render_template(
        "driver_dashboard.html",
        driver=driver,
        assignment=assignment,
        stops=_parse_stops(assignment["stops"]) if assignment else [],
        active_trip=active_trip,
        latest_location=latest_location,
        recent_trips=recent_trips,
    )


@app.route("/api/driver/trip/start", methods=["POST"])
@role_required("driver")
def api_driver_start_trip():
    conn = get_db_connection()
    driver_id = session["user_id"]
    assignment = conn.execute(
        """
        SELECT b.id AS bus_id, b.bus_number, r.route_name
        FROM driver_assignments da
        JOIN buses b ON da.bus_id = b.id
        LEFT JOIN routes r ON b.route_id = r.id
        WHERE da.driver_id = ?
        """,
        (driver_id,),
    ).fetchone()

    if not assignment:
        conn.close()
        return jsonify({"error": "No bus is assigned to your account. Contact admin."}), 400

    bus_id = assignment["bus_id"]

    # Close any previous unclosed trips for this bus
    conn.execute(
        "UPDATE trips SET status = 'Completed', ended_at = CURRENT_TIMESTAMP WHERE bus_id = ? AND status = 'Active'",
        (bus_id,),
    )

    cursor = conn.execute(
        "INSERT INTO trips (bus_id, driver_id, status) VALUES (?, ?, 'Active')",
        (bus_id, driver_id),
    )
    trip_id = cursor.lastrowid
    conn.execute("UPDATE buses SET status = 'Active' WHERE id = ?", (bus_id,))

    data = request.get_json(silent=True) or {}
    lat = data.get("latitude")
    lng = data.get("longitude")
    if lat is not None and lng is not None:
        try:
            lat_f, lng_f = float(lat), float(lng)
            if -90 <= lat_f <= 90 and -180 <= lng_f <= 180:
                conn.execute(
                    "INSERT INTO bus_locations (bus_id, trip_id, latitude, longitude, speed, is_demo) VALUES (?, ?, ?, ?, ?, 0)",
                    (bus_id, trip_id, lat_f, lng_f, float(data.get("speed") or 0)),
                )
        except (TypeError, ValueError):
            pass

    route_label = assignment["route_name"] or "assigned route"
    conn.execute(
        "INSERT INTO notifications (title, message, type, bus_id, sender_id) VALUES (?, ?, 'success', ?, ?)",
        (
            f"Bus {assignment['bus_number']} Started Trip",
            f"Bus {assignment['bus_number']} has started its trip on {route_label}.",
            bus_id,
            driver_id,
        ),
    )

    conn.commit()
    conn.close()
    return jsonify({"success": True, "trip_id": trip_id, "status": "Active"})


@app.route("/api/driver/trip/end", methods=["POST"])
@role_required("driver")
def api_driver_end_trip():
    conn = get_db_connection()
    driver_id = session["user_id"]
    assignment = conn.execute(
        """
        SELECT b.id AS bus_id, b.bus_number
        FROM driver_assignments da
        JOIN buses b ON da.bus_id = b.id
        WHERE da.driver_id = ?
        """,
        (driver_id,),
    ).fetchone()

    if not assignment:
        conn.close()
        return jsonify({"error": "No bus assigned."}), 400

    bus_id = assignment["bus_id"]
    conn.execute(
        "UPDATE trips SET status = 'Completed', ended_at = CURRENT_TIMESTAMP WHERE bus_id = ? AND status = 'Active'",
        (bus_id,),
    )
    conn.execute("UPDATE buses SET status = 'Available' WHERE id = ?", (bus_id,))
    conn.execute(
        "INSERT INTO notifications (title, message, type, bus_id, sender_id) VALUES (?, ?, 'info', ?, ?)",
        (
            f"Bus {assignment['bus_number']} Trip Completed",
            f"Bus {assignment['bus_number']} has completed its trip and arrived at destination.",
            bus_id,
            driver_id,
        ),
    )

    conn.commit()
    conn.close()
    return jsonify({"success": True, "status": "Completed"})


@app.route("/api/driver/location", methods=["POST"])
@role_required("driver")
def api_driver_update_location():
    data = request.get_json(silent=True) or {}
    try:
        lat = float(data.get("latitude"))
        lng = float(data.get("longitude"))
        speed = float(data.get("speed") or 0)
    except (TypeError, ValueError):
        return jsonify({"error": "Valid latitude and longitude are required."}), 400

    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        return jsonify({"error": "Coordinates out of valid GPS range."}), 400

    conn = get_db_connection()
    driver_id = session["user_id"]
    assignment = conn.execute(
        """
        SELECT b.id AS bus_id, b.bus_number
        FROM driver_assignments da
        JOIN buses b ON da.bus_id = b.id
        WHERE da.driver_id = ?
        """,
        (driver_id,),
    ).fetchone()

    if not assignment:
        conn.close()
        return jsonify({"error": "No bus assigned to your account."}), 400

    bus_id = assignment["bus_id"]
    active_trip = conn.execute(
        "SELECT id FROM trips WHERE bus_id = ? AND status = 'Active' ORDER BY id DESC LIMIT 1",
        (bus_id,),
    ).fetchone()
    trip_id = active_trip["id"] if active_trip else None

    conn.execute(
        "INSERT INTO bus_locations (bus_id, trip_id, latitude, longitude, speed, is_demo) VALUES (?, ?, ?, ?, ?, 0)",
        (bus_id, trip_id, lat, lng, max(0.0, speed)),
    )

    # Real proximity alert check against student stop coordinates when trip is Active
    if trip_id:
        stops = conn.execute(
            """
            SELECT DISTINCT stop_name, stop_lat, stop_lng
            FROM student_assignments
            WHERE bus_id = ? AND stop_lat IS NOT NULL AND stop_lng IS NOT NULL
            """,
            (bus_id,),
        ).fetchall()
        for stop in stops:
            dist = haversine_km(lat, lng, stop["stop_lat"], stop["stop_lng"])
            if dist <= 0.5:
                title = f"Bus {assignment['bus_number']} Approaching {stop['stop_name']}"
                already_sent = conn.execute(
                    """
                    SELECT 1 FROM notifications
                    WHERE bus_id = ? AND title = ? AND created_at >= (SELECT started_at FROM trips WHERE id = ?)
                    """,
                    (bus_id, title, trip_id),
                ).fetchone()
                if not already_sent:
                    conn.execute(
                        "INSERT INTO notifications (title, message, type, bus_id, sender_id) VALUES (?, ?, 'warning', ?, ?)",
                        (
                            title,
                            f"Bus {assignment['bus_number']} is within {round(dist * 1000)}m of {stop['stop_name']}.",
                            bus_id,
                            driver_id,
                        ),
                    )

    conn.commit()
    latest = conn.execute(
        "SELECT latitude, longitude, speed, is_demo, recorded_at FROM bus_locations WHERE bus_id = ? ORDER BY id DESC LIMIT 1",
        (bus_id,),
    ).fetchone()
    conn.close()
    return jsonify({"success": True, "location": dict(latest)})


# ---------------------------------------------------------------------------
# Admin Dashboard & Management Routes
# ---------------------------------------------------------------------------

@app.route("/admin/dashboard")
@role_required("admin")
def admin_dashboard():
    conn = get_db_connection()

    counts = {
        "total_buses": conn.execute("SELECT COUNT(*) FROM buses").fetchone()[0],
        "total_routes": conn.execute("SELECT COUNT(*) FROM routes").fetchone()[0],
        "total_students": conn.execute("SELECT COUNT(*) FROM users WHERE role = 'student'").fetchone()[0],
        "total_drivers": conn.execute("SELECT COUNT(*) FROM users WHERE role = 'driver'").fetchone()[0],
        "active_trips": conn.execute("SELECT COUNT(*) FROM trips WHERE status = 'Active'").fetchone()[0],
    }

    buses = conn.execute(
        """
        SELECT b.*, r.route_name,
               d.id AS driver_id, d.full_name AS driver_name, d.username AS driver_username,
               (SELECT COUNT(*) FROM student_assignments sa WHERE sa.bus_id = b.id) AS student_count
        FROM buses b
        LEFT JOIN routes r ON b.route_id = r.id
        LEFT JOIN driver_assignments da ON da.bus_id = b.id
        LEFT JOIN users d ON da.driver_id = d.id
        ORDER BY b.bus_number ASC
        """
    ).fetchall()

    routes_raw = conn.execute("SELECT * FROM routes ORDER BY route_name ASC").fetchall()
    routes = []
    for r in routes_raw:
        item = dict(r)
        item["stops_list"] = _parse_stops(r["stops"])
        item["stops_names"] = ", ".join(s["name"] for s in item["stops_list"])
        routes.append(item)

    users = conn.execute(
        """
        SELECT u.id, u.username, u.role, u.full_name, u.email, u.phone, u.created_at,
               COALESCE(sb.id, db.id) AS assigned_bus_id,
               COALESCE(sb.bus_number, db.bus_number) AS assigned_bus_number,
               sa.stop_name, sa.stop_lat, sa.stop_lng
        FROM users u
        LEFT JOIN student_assignments sa ON sa.student_id = u.id
        LEFT JOIN buses sb ON sa.bus_id = sb.id
        LEFT JOIN driver_assignments da ON da.driver_id = u.id
        LEFT JOIN buses db ON da.bus_id = db.id
        ORDER BY u.role ASC, u.username ASC
        """
    ).fetchall()

    trips = conn.execute(
        """
        SELECT t.*, b.bus_number, r.route_name, u.full_name AS driver_name
        FROM trips t
        JOIN buses b ON t.bus_id = b.id
        LEFT JOIN routes r ON b.route_id = r.id
        JOIN users u ON t.driver_id = u.id
        ORDER BY t.id DESC LIMIT 25
        """
    ).fetchall()

    notifications = conn.execute(
        """
        SELECT n.*, b.bus_number
        FROM notifications n
        LEFT JOIN buses b ON n.bus_id = b.id
        ORDER BY n.id DESC LIMIT 30
        """
    ).fetchall()

    conn.close()
    return render_template(
        "admin_dashboard.html",
        counts=counts,
        buses=buses,
        routes=routes,
        users=users,
        trips=trips,
        notifications=notifications,
    )


@app.route("/admin/buses/add", methods=["POST"])
@role_required("admin")
def admin_add_bus():
    bus_number = request.form.get("bus_number", "").strip()
    capacity = request.form.get("capacity", "40").strip()
    route_id = request.form.get("route_id") or None
    status = request.form.get("status", "Available")
    driver_id = request.form.get("driver_id") or None

    if not bus_number or status not in ("Active", "Available", "Inactive"):
        flash("Please provide a valid bus number and status.", "danger")
        return redirect(url_for("admin_dashboard") + "#buses")

    try:
        cap_int = max(1, int(capacity))
    except ValueError:
        cap_int = 40

    conn = get_db_connection()
    try:
        cur = conn.execute(
            "INSERT INTO buses (bus_number, capacity, route_id, status) VALUES (?, ?, ?, ?)",
            (bus_number, cap_int, int(route_id) if route_id else None, status),
        )
        bus_id = cur.lastrowid
        if driver_id:
            conn.execute("DELETE FROM driver_assignments WHERE driver_id = ?", (int(driver_id),))
            conn.execute("INSERT INTO driver_assignments (driver_id, bus_id) VALUES (?, ?)", (int(driver_id), bus_id))
        conn.commit()
        flash(f"Bus {bus_number} added successfully.", "success")
    except Exception as exc:
        conn.rollback()
        flash(f"Could not add bus: {exc}", "danger")
    finally:
        conn.close()
    return redirect(url_for("admin_dashboard") + "#buses")


@app.route("/admin/buses/<int:bus_id>/edit", methods=["POST"])
@role_required("admin")
def admin_edit_bus(bus_id):
    bus_number = request.form.get("bus_number", "").strip()
    capacity = request.form.get("capacity", "40").strip()
    route_id = request.form.get("route_id") or None
    status = request.form.get("status", "Available")
    driver_id = request.form.get("driver_id") or None

    if not bus_number or status not in ("Active", "Available", "Inactive"):
        flash("Invalid bus details.", "danger")
        return redirect(url_for("admin_dashboard") + "#buses")

    try:
        cap_int = max(1, int(capacity))
    except ValueError:
        cap_int = 40

    conn = get_db_connection()
    try:
        conn.execute(
            "UPDATE buses SET bus_number = ?, capacity = ?, route_id = ?, status = ? WHERE id = ?",
            (bus_number, cap_int, int(route_id) if route_id else None, status, bus_id),
        )
        conn.execute("DELETE FROM driver_assignments WHERE bus_id = ?", (bus_id,))
        if driver_id:
            conn.execute("DELETE FROM driver_assignments WHERE driver_id = ?", (int(driver_id),))
            conn.execute("INSERT INTO driver_assignments (driver_id, bus_id) VALUES (?, ?)", (int(driver_id), bus_id))
        conn.commit()
        flash(f"Bus {bus_number} updated.", "success")
    except Exception as exc:
        conn.rollback()
        flash(f"Could not update bus: {exc}", "danger")
    finally:
        conn.close()
    return redirect(url_for("admin_dashboard") + "#buses")


@app.route("/admin/buses/<int:bus_id>/delete", methods=["POST"])
@role_required("admin")
def admin_delete_bus(bus_id):
    conn = get_db_connection()
    conn.execute("DELETE FROM buses WHERE id = ?", (bus_id,))
    conn.commit()
    conn.close()
    flash("Bus deleted successfully.", "info")
    return redirect(url_for("admin_dashboard") + "#buses")


@app.route("/admin/routes/add", methods=["POST"])
@role_required("admin")
def admin_add_route():
    route_name = request.form.get("route_name", "").strip()
    start_point = request.form.get("start_point", "").strip()
    end_point = request.form.get("end_point", "").strip()
    stops_text = request.form.get("stops", "").strip()
    duration = request.form.get("estimated_duration_min", "30").strip()

    if not route_name or not start_point or not end_point:
        flash("Route name, start point, and end point are required.", "danger")
        return redirect(url_for("admin_dashboard") + "#routes")

    stops_json = json.dumps(_parse_stops(stops_text))
    try:
        dur_int = max(1, int(duration))
    except ValueError:
        dur_int = 30

    conn = get_db_connection()
    try:
        conn.execute(
            "INSERT INTO routes (route_name, start_point, end_point, stops, estimated_duration_min) VALUES (?, ?, ?, ?, ?)",
            (route_name, start_point, end_point, stops_json, dur_int),
        )
        conn.commit()
        flash(f"Route '{route_name}' added.", "success")
    except Exception as exc:
        conn.rollback()
        flash(f"Could not add route: {exc}", "danger")
    finally:
        conn.close()
    return redirect(url_for("admin_dashboard") + "#routes")


@app.route("/admin/routes/<int:route_id>/edit", methods=["POST"])
@role_required("admin")
def admin_edit_route(route_id):
    route_name = request.form.get("route_name", "").strip()
    start_point = request.form.get("start_point", "").strip()
    end_point = request.form.get("end_point", "").strip()
    stops_text = request.form.get("stops", "").strip()
    duration = request.form.get("estimated_duration_min", "30").strip()

    if not route_name or not start_point or not end_point:
        flash("Route name, start point, and end point are required.", "danger")
        return redirect(url_for("admin_dashboard") + "#routes")

    stops_json = json.dumps(_parse_stops(stops_text))
    try:
        dur_int = max(1, int(duration))
    except ValueError:
        dur_int = 30

    conn = get_db_connection()
    try:
        conn.execute(
            "UPDATE routes SET route_name = ?, start_point = ?, end_point = ?, stops = ?, estimated_duration_min = ? WHERE id = ?",
            (route_name, start_point, end_point, stops_json, dur_int, route_id),
        )
        conn.commit()
        flash(f"Route '{route_name}' updated.", "success")
    except Exception as exc:
        conn.rollback()
        flash(f"Could not update route: {exc}", "danger")
    finally:
        conn.close()
    return redirect(url_for("admin_dashboard") + "#routes")


@app.route("/admin/routes/<int:route_id>/delete", methods=["POST"])
@role_required("admin")
def admin_delete_route(route_id):
    conn = get_db_connection()
    conn.execute("DELETE FROM routes WHERE id = ?", (route_id,))
    conn.commit()
    conn.close()
    flash("Route deleted.", "info")
    return redirect(url_for("admin_dashboard") + "#routes")


@app.route("/admin/users/add", methods=["POST"])
@role_required("admin")
def admin_add_user():
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    role = request.form.get("role", "student")
    full_name = request.form.get("full_name", "").strip()
    email = request.form.get("email", "").strip()
    phone = request.form.get("phone", "").strip()
    bus_id = request.form.get("bus_id") or None
    stop_name = request.form.get("stop_name", "").strip()

    if not username or not password or role not in ("student", "driver", "admin"):
        flash("Username, password, and valid role are required.", "danger")
        return redirect(url_for("admin_dashboard") + "#users")

    conn = get_db_connection()
    try:
        cur = conn.execute(
            "INSERT INTO users (username, password, role, full_name, email, phone) VALUES (?, ?, ?, ?, ?, ?)",
            (username, generate_password_hash(password), role, full_name or username, email, phone),
        )
        user_id = cur.lastrowid
        if bus_id and role == "student":
            conn.execute(
                "INSERT INTO student_assignments (student_id, bus_id, stop_name) VALUES (?, ?, ?)",
                (user_id, int(bus_id), stop_name or "Main Stop"),
            )
        elif bus_id and role == "driver":
            conn.execute("DELETE FROM driver_assignments WHERE bus_id = ?", (int(bus_id),))
            conn.execute(
                "INSERT INTO driver_assignments (driver_id, bus_id) VALUES (?, ?)",
                (user_id, int(bus_id)),
            )
        conn.commit()
        flash(f"User '{username}' ({role}) created.", "success")
    except Exception as exc:
        conn.rollback()
        flash(f"Could not create user: {exc}", "danger")
    finally:
        conn.close()
    return redirect(url_for("admin_dashboard") + "#users")


@app.route("/admin/users/<int:user_id>/edit", methods=["POST"])
@role_required("admin")
def admin_edit_user(user_id):
    full_name = request.form.get("full_name", "").strip()
    email = request.form.get("email", "").strip()
    phone = request.form.get("phone", "").strip()
    new_password = request.form.get("password", "")
    bus_id = request.form.get("bus_id") or None
    stop_name = request.form.get("stop_name", "").strip()

    conn = get_db_connection()
    user = conn.execute("SELECT id, role FROM users WHERE id = ?", (user_id,)).fetchone()
    if not user:
        conn.close()
        flash("User not found.", "danger")
        return redirect(url_for("admin_dashboard") + "#users")

    try:
        if new_password:
            conn.execute(
                "UPDATE users SET full_name = ?, email = ?, phone = ?, password = ? WHERE id = ?",
                (full_name, email, phone, generate_password_hash(new_password), user_id),
            )
        else:
            conn.execute(
                "UPDATE users SET full_name = ?, email = ?, phone = ? WHERE id = ?",
                (full_name, email, phone, user_id),
            )

        if user["role"] == "student":
            conn.execute("DELETE FROM student_assignments WHERE student_id = ?", (user_id,))
            if bus_id:
                conn.execute(
                    "INSERT INTO student_assignments (student_id, bus_id, stop_name) VALUES (?, ?, ?)",
                    (user_id, int(bus_id), stop_name or "Main Stop"),
                )
        elif user["role"] == "driver":
            conn.execute("DELETE FROM driver_assignments WHERE driver_id = ?", (user_id,))
            if bus_id:
                conn.execute("DELETE FROM driver_assignments WHERE bus_id = ?", (int(bus_id),))
                conn.execute(
                    "INSERT INTO driver_assignments (driver_id, bus_id) VALUES (?, ?)",
                    (user_id, int(bus_id)),
                )
        conn.commit()
        flash("User updated successfully.", "success")
    except Exception as exc:
        conn.rollback()
        flash(f"Could not update user: {exc}", "danger")
    finally:
        conn.close()
    return redirect(url_for("admin_dashboard") + "#users")


@app.route("/admin/users/<int:user_id>/delete", methods=["POST"])
@role_required("admin")
def admin_delete_user(user_id):
    if user_id == session["user_id"]:
        flash("You cannot delete your own active admin account.", "warning")
        return redirect(url_for("admin_dashboard") + "#users")

    conn = get_db_connection()
    conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
    conn.commit()
    conn.close()
    flash("User deleted.", "info")
    return redirect(url_for("admin_dashboard") + "#users")


@app.route("/admin/notifications/send", methods=["POST"])
@role_required("admin")
def admin_send_notification():
    title = request.form.get("title", "").strip()
    message = request.form.get("message", "").strip()
    notif_type = request.form.get("type", "info")
    bus_id = request.form.get("bus_id") or None

    if not title or not message or notif_type not in ("info", "warning", "success", "alert"):
        flash("Notification title, message, and type are required.", "danger")
        return redirect(url_for("admin_dashboard") + "#notifications")

    conn = get_db_connection()
    conn.execute(
        "INSERT INTO notifications (title, message, type, bus_id, sender_id) VALUES (?, ?, ?, ?, ?)",
        (title, message, notif_type, int(bus_id) if bus_id else None, session["user_id"]),
    )
    conn.commit()
    conn.close()
    flash("Notification sent successfully.", "success")
    return redirect(url_for("admin_dashboard") + "#notifications")


@app.route("/api/admin/locations")
@role_required("admin")
def api_admin_locations():
    conn = get_db_connection()
    rows = conn.execute(
        """
        SELECT
            b.id AS bus_id, b.bus_number, b.status AS bus_status,
            r.route_name, r.stops,
            d.full_name AS driver_name,
            bl.latitude, bl.longitude, bl.speed, bl.is_demo, bl.recorded_at
        FROM buses b
        LEFT JOIN routes r ON b.route_id = r.id
        LEFT JOIN driver_assignments da ON da.bus_id = b.id
        LEFT JOIN users d ON da.driver_id = d.id
        LEFT JOIN bus_locations bl ON bl.id = (
            SELECT id FROM bus_locations WHERE bus_id = b.id ORDER BY id DESC LIMIT 1
        )
        ORDER BY b.bus_number ASC
        """
    ).fetchall()
    conn.close()

    buses_data = []
    for row in rows:
        item = dict(row)
        item["stops"] = _parse_stops(row["stops"])
        item["is_demo"] = bool(row["is_demo"]) if row["is_demo"] is not None else False
        buses_data.append(item)

    return jsonify({"buses": buses_data})


# ---------------------------------------------------------------------------
# Error Handlers
# ---------------------------------------------------------------------------

@app.errorhandler(403)
def forbidden(err):
    return render_template("login.html", role="student", error_message=str(err)), 403


if __name__ == "__main__":
    debug_mode = os.environ.get("FLASK_DEBUG", "True").lower() == "true"
    app.run(debug=debug_mode)
