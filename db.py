import json
import os
import sqlite3
from werkzeug.security import generate_password_hash

DEFAULT_DB_PATH = os.environ.get("DATABASE_PATH", "college_bus.db")


def get_db_connection(db_path=None):
    """Create a SQLite connection with row_factory and foreign keys enabled."""
    path = db_path or os.environ.get("DATABASE_PATH", DEFAULT_DB_PATH)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _ensure_column(cursor, table_name, column_name, column_def):
    """Safely add a column to an existing table if it does not already exist."""
    existing = {
        row[1] for row in cursor.execute(f"PRAGMA table_info({table_name})").fetchall()
    }
    if column_name not in existing:
        cursor.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_def}")


def init_db(db_path=None):
    """Initialize all tables, run safe migrations, and seed demonstration data."""
    conn = get_db_connection(db_path)
    cursor = conn.cursor()

    # 1. Users table (preserve existing rows and migrate new columns safely)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('student', 'admin', 'driver')),
            full_name TEXT,
            email TEXT,
            phone TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    _ensure_column(cursor, "users", "full_name", "TEXT")
    _ensure_column(cursor, "users", "email", "TEXT")
    _ensure_column(cursor, "users", "phone", "TEXT")
    _ensure_column(cursor, "users", "created_at", "TIMESTAMP")

    # 2. Routes table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS routes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            route_name TEXT UNIQUE NOT NULL,
            start_point TEXT NOT NULL,
            end_point TEXT NOT NULL,
            stops TEXT NOT NULL DEFAULT '[]',
            estimated_duration_min INTEGER NOT NULL DEFAULT 30,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # 3. Buses table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS buses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            bus_number TEXT UNIQUE NOT NULL,
            capacity INTEGER NOT NULL DEFAULT 40,
            route_id INTEGER,
            status TEXT NOT NULL DEFAULT 'Available'
                CHECK(status IN ('Active', 'Available', 'Inactive')),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (route_id) REFERENCES routes(id) ON DELETE SET NULL
        )
    """)

    # 4. Driver assignments
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS driver_assignments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            driver_id INTEGER UNIQUE NOT NULL,
            bus_id INTEGER UNIQUE NOT NULL,
            assigned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (driver_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (bus_id) REFERENCES buses(id) ON DELETE CASCADE
        )
    """)

    # 5. Student assignments
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS student_assignments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER UNIQUE NOT NULL,
            bus_id INTEGER NOT NULL,
            stop_name TEXT,
            stop_lat REAL,
            stop_lng REAL,
            assigned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (student_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (bus_id) REFERENCES buses(id) ON DELETE CASCADE
        )
    """)

    # 6. Trips table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS trips (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            bus_id INTEGER NOT NULL,
            driver_id INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'Active'
                CHECK(status IN ('Active', 'Completed')),
            started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            ended_at TIMESTAMP,
            FOREIGN KEY (bus_id) REFERENCES buses(id) ON DELETE CASCADE,
            FOREIGN KEY (driver_id) REFERENCES users(id) ON DELETE CASCADE
        )
    """)

    # 7. Bus locations table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS bus_locations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            bus_id INTEGER NOT NULL,
            trip_id INTEGER,
            latitude REAL NOT NULL,
            longitude REAL NOT NULL,
            speed REAL DEFAULT 0,
            is_demo INTEGER NOT NULL DEFAULT 0,
            recorded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (bus_id) REFERENCES buses(id) ON DELETE CASCADE,
            FOREIGN KEY (trip_id) REFERENCES trips(id) ON DELETE SET NULL
        )
    """)

    # 8. Notifications table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS notifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            message TEXT NOT NULL,
            type TEXT NOT NULL DEFAULT 'info'
                CHECK(type IN ('info', 'warning', 'success', 'alert')),
            bus_id INTEGER,
            sender_id INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (bus_id) REFERENCES buses(id) ON DELETE CASCADE,
            FOREIGN KEY (sender_id) REFERENCES users(id) ON DELETE SET NULL
        )
    """)

    # 9. Per-user notification read receipts
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS notification_reads (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            notification_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            read_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(notification_id, user_id),
            FOREIGN KEY (notification_id) REFERENCES notifications(id) ON DELETE CASCADE,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
    """)

    _seed_demo_data(cursor)

    conn.commit()
    conn.close()


def _seed_demo_data(cursor):
    """Insert demonstration users, routes, buses, assignments, and sample notifications."""
    demo_users = [
        ("admin", "admin123", "admin", "System Administrator", "admin@collegebus.edu", "9876543210"),
        ("student1", "student123", "student", "Aarav Sharma", "student1@collegebus.edu", "9876543211"),
        ("student2", "student123", "student", "Priya Patel", "student2@collegebus.edu", "9876543212"),
        ("driver1", "driver123", "driver", "Rajesh Kumar", "driver1@collegebus.edu", "9876543213"),
        ("driver2", "driver123", "driver", "Vikram Singh", "driver2@collegebus.edu", "9876543214"),
    ]

    for username, password, role, full_name, email, phone in demo_users:
        cursor.execute(
            """
            INSERT OR IGNORE INTO users (username, password, role, full_name, email, phone)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (username, generate_password_hash(password), role, full_name, email, phone),
        )
        # Backfill profile fields if user already existed from earlier schema
        cursor.execute(
            """
            UPDATE users
            SET full_name = COALESCE(NULLIF(full_name, ''), ?),
                email = COALESCE(NULLIF(email, ''), ?),
                phone = COALESCE(NULLIF(phone, ''), ?)
            WHERE username = ?
            """,
            (full_name, email, phone, username),
        )

    # Seed routes only if none exist yet
    route_count = cursor.execute("SELECT COUNT(*) FROM routes").fetchone()[0]
    if route_count == 0:
        central_stops = json.dumps([
            {"name": "City Center Hub", "lat": 12.9716, "lng": 77.5946},
            {"name": "MG Road Junction", "lat": 12.9756, "lng": 77.6066},
            {"name": "Indiranagar Gate", "lat": 12.9784, "lng": 77.6408},
            {"name": "College Main Campus", "lat": 12.9850, "lng": 77.6650},
        ])
        north_stops = json.dumps([
            {"name": "Hebbal Flyover", "lat": 13.0358, "lng": 77.5970},
            {"name": "RT Nagar", "lat": 13.0210, "lng": 77.5950},
            {"name": "Mekhri Circle", "lat": 13.0110, "lng": 77.5830},
            {"name": "College Main Campus", "lat": 12.9850, "lng": 77.6650},
        ])
        south_stops = json.dumps([
            {"name": "Jayanagar 4th Block", "lat": 12.9250, "lng": 77.5838},
            {"name": "Lalbagh Gate", "lat": 12.9507, "lng": 77.5848},
            {"name": "Koramangala", "lat": 12.9352, "lng": 77.6245},
            {"name": "College Main Campus", "lat": 12.9850, "lng": 77.6650},
        ])

        cursor.executemany(
            """
            INSERT INTO routes (route_name, start_point, end_point, stops, estimated_duration_min)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                ("Central Route", "City Center Hub", "College Main Campus", central_stops, 25),
                ("North Route", "Hebbal Flyover", "College Main Campus", north_stops, 35),
                ("South Route", "Jayanagar 4th Block", "College Main Campus", south_stops, 40),
            ],
        )

    # Seed buses only if none exist yet
    bus_count = cursor.execute("SELECT COUNT(*) FROM buses").fetchone()[0]
    if bus_count == 0:
        routes = {
            row["route_name"]: row["id"]
            for row in cursor.execute("SELECT id, route_name FROM routes").fetchall()
        }
        cursor.executemany(
            """
            INSERT INTO buses (bus_number, capacity, route_id, status)
            VALUES (?, ?, ?, ?)
            """,
            [
                ("B1", 45, routes.get("Central Route"), "Available"),
                ("B2", 40, routes.get("North Route"), "Available"),
                ("B3", 50, routes.get("South Route"), "Inactive"),
            ],
        )

    # Map demo driver1 -> B1, driver2 -> B2 if not yet assigned
    users = {
        row["username"]: row["id"]
        for row in cursor.execute("SELECT id, username FROM users").fetchall()
    }
    buses = {
        row["bus_number"]: row["id"]
        for row in cursor.execute("SELECT id, bus_number FROM buses").fetchall()
    }

    if users.get("driver1") and buses.get("B1"):
        cursor.execute(
            "INSERT OR IGNORE INTO driver_assignments (driver_id, bus_id) VALUES (?, ?)",
            (users["driver1"], buses["B1"]),
        )
    if users.get("driver2") and buses.get("B2"):
        cursor.execute(
            "INSERT OR IGNORE INTO driver_assignments (driver_id, bus_id) VALUES (?, ?)",
            (users["driver2"], buses["B2"]),
        )

    # Map demo student1 -> B1 (MG Road Junction), student2 -> B2 (RT Nagar)
    if users.get("student1") and buses.get("B1"):
        cursor.execute(
            """
            INSERT OR IGNORE INTO student_assignments (student_id, bus_id, stop_name, stop_lat, stop_lng)
            VALUES (?, ?, ?, ?, ?)
            """,
            (users["student1"], buses["B1"], "MG Road Junction", 12.9756, 77.6066),
        )
    if users.get("student2") and buses.get("B2"):
        cursor.execute(
            """
            INSERT OR IGNORE INTO student_assignments (student_id, bus_id, stop_name, stop_lat, stop_lng)
            VALUES (?, ?, ?, ?, ?)
            """,
            (users["student2"], buses["B2"], "RT Nagar", 13.0210, 77.5950),
        )

    # Seed demonstration location for B1 & B2 if no locations exist (clearly flagged is_demo=1)
    loc_count = cursor.execute("SELECT COUNT(*) FROM bus_locations").fetchone()[0]
    if loc_count == 0:
        if buses.get("B1"):
            cursor.execute(
                """
                INSERT INTO bus_locations (bus_id, latitude, longitude, speed, is_demo)
                VALUES (?, ?, ?, ?, 1)
                """,
                (buses["B1"], 12.9735, 77.6005, 0),
            )
        if buses.get("B2"):
            cursor.execute(
                """
                INSERT INTO bus_locations (bus_id, latitude, longitude, speed, is_demo)
                VALUES (?, ?, ?, ?, 1)
                """,
                (buses["B2"], 13.0280, 77.5960, 0),
            )

    # Seed sample notifications if none exist
    notif_count = cursor.execute("SELECT COUNT(*) FROM notifications").fetchone()[0]
    if notif_count == 0:
        admin_id = users.get("admin")
        b1_id = buses.get("B1")
        cursor.executemany(
            """
            INSERT INTO notifications (title, message, type, bus_id, sender_id)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                (
                    "Morning Schedule Active",
                    "Bus B1 is assigned to the Central Route. Watch for live updates when the driver starts the trip.",
                    "info",
                    b1_id,
                    admin_id,
                ),
                (
                    "Campus Transport Notice",
                    "Please arrive at your designated bus stop 5 minutes before the scheduled pickup time.",
                    "warning",
                    None,
                    admin_id,
                ),
            ],
        )


if __name__ == "__main__":
    init_db()
    print("Database initialized and migrated successfully!")
