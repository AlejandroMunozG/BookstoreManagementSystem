"""
Bookstore Management System
Module: database.py
Author: Alejandro Munoz Garcia (Scrum Master)
Sprint: Sprint 1 & Sprint 2 (October 6–November 2, 2026)
Description: Manages SQLite database connections, 23-table schema initialization,
             RBAC permission seeding, audit trigger installation, and default admin seeding.
"""

import sqlite3
import os
import sys
import hashlib

# Where files live. Running from source: schema.sql and bookstore.db sit next to
# these .py files, no matter which folder the program was started from.
# Packaged app (PyInstaller): schema.sql is bundled inside the app, and the
# database goes in a writable folder in the user's home directory, because an
# installed app's own folder is often read-only and is replaced on each rebuild.
# Set the BOOKSTORE_DB environment variable to use a different database file.

def _resource_dir():
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def _default_db_path():
    if os.environ.get("BOOKSTORE_DB"):
        return os.environ["BOOKSTORE_DB"]
    if getattr(sys, "frozen", False):
        data_dir = os.path.join(os.path.expanduser("~"), "BookstoreManagementSystem")
        os.makedirs(data_dir, exist_ok=True)
        return os.path.join(data_dir, "bookstore.db")
    return os.path.join(_resource_dir(), "bookstore.db")


DB_NAME = _default_db_path()
SCHEMA_FILE = os.path.join(_resource_dir(), "schema.sql")

DEFAULT_PERMISSIONS = [
    ("inventory.view", "View book inventory"),
    ("inventory.edit", "Add, update, and adjust book stock"),
    ("inventory.deactivate", "Deactivate or reactivate catalog books"),
    ("catalog.search", "Search books by title, author, or ISBN"),
    ("sales.process", "Complete customer sales transactions"),
    ("sales.view", "View recent sales history"),
    ("suppliers.view", "View suppliers and change history"),
    ("suppliers.manage", "Create, edit, or deactivate suppliers"),
    ("supplier_orders.view", "View supplier purchase orders"),
    ("supplier_orders.manage", "Create, update status, and receive supplier orders"),
    ("special_orders.use", "Create and manage customer special orders"),
    ("reports.inventory", "Generate and export inventory reports"),
    ("reports.orders", "Generate and export supplier/customer order reports"),
    ("reports.sales", "Generate and export sales reports"),
    ("users.manage", "Create users and manage roles/status"),
    ("roles.manage", "Modify role assignments and permissions"),
    ("audit.view", "View and export system security and audit logs"),
    ("backup.manage", "Create, verify, and restore database backups"),
]

STAFF_PERMISSION_CODES = {
    "inventory.view",
    "inventory.edit",
    "catalog.search",
    "sales.process",
    "sales.view",
    "suppliers.view",
    "supplier_orders.view",
    "special_orders.use",
}


def get_connection():
    connection = sqlite3.connect(DB_NAME)
    connection.execute("PRAGMA foreign_keys = ON;")
    connection.row_factory = sqlite3.Row
    return connection


def hash_password(password):
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


def initialize_db():
    if not os.path.exists(SCHEMA_FILE):
        raise FileNotFoundError(f"Could not find the database schema file: {SCHEMA_FILE}")

    with get_connection() as connection:
        with open(SCHEMA_FILE, "r") as f:
            sql_script = f.read()

        connection.executescript(sql_script)

        # Ensure Sprint 2 audit_logs table and database triggers exist
        import audit_service
        audit_service.ensure_audit_infrastructure(connection)

        cursor = connection.cursor()

        # 1. Seed Roles table if empty (Owner = 1, Staff = 2)
        cursor.execute("SELECT COUNT(*) FROM roles;")
        if cursor.fetchone()[0] == 0:
            cursor.execute("INSERT INTO roles (role_id, role_name) VALUES (1, 'owner'), (2, 'staff');")
            connection.commit()

        # 2. Seed Permissions and Role-Permission mappings (EP-03 / S2-T01)
        for code, desc in DEFAULT_PERMISSIONS:
            cursor.execute(
                "INSERT OR IGNORE INTO permissions (permission_code, description) VALUES (?, ?);",
                (code, desc),
            )
        cursor.execute("SELECT permission_id, permission_code FROM permissions;")
        perm_rows = cursor.fetchall()
        for prow in perm_rows:
            pid = prow["permission_id"]
            pcode = prow["permission_code"]
            # Owner (role_id=1) gets all permissions
            cursor.execute(
                "INSERT OR IGNORE INTO role_permissions (role_id, permission_id) VALUES (1, ?);",
                (pid,),
            )
            # Staff (role_id=2) gets staff-approved operational permissions
            if pcode in STAFF_PERMISSION_CODES:
                cursor.execute(
                    "INSERT OR IGNORE INTO role_permissions (role_id, permission_id) VALUES (2, ?);",
                    (pid,),
                )

        # 3. Seed Default Admin user if empty
        cursor.execute("SELECT COUNT(*) FROM users;")
        if cursor.fetchone()[0] == 0:
            default_user = "admin"
            default_email = "admin@bookstore.com"
            default_pass = "admin123"
            hashed = hash_password(default_pass)

            cursor.execute(
                """
                INSERT INTO users (role_id, username, email, password_hash, active) 
                VALUES (1, ?, ?, ?, 1);
                """,
                (default_user, default_email, hashed),
            )
        connection.commit()


if __name__ == "__main__":
    initialize_db()