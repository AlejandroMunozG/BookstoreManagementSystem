"""
Bookstore Management System
Module: database.py
Author: Alejandro Munoz Garcia (Scrum Master)
Sprint: Sprint 1 (October 6–19, 2026)
Description: Manages SQLite database connections, schema initialization,
             and default administrative account seeding (Updated for 23-table RBAC schema).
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


def get_connection():
    connection = sqlite3.connect(DB_NAME)
    connection.execute("PRAGMA foreign_keys = ON;")
    connection.row_factory = sqlite3.Row
    return connection


def hash_password(password):
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


def initialize_db():
    if not os.path.exists(SCHEMA_FILE):
        # raise instead of returning, so the app reports the problem instead of
        # opening a login window with no tables behind it
        raise FileNotFoundError(f"Could not find the database schema file: {SCHEMA_FILE}")

    with get_connection() as connection:
        with open(SCHEMA_FILE, "r") as f:
            sql_script = f.read()

        # Executes the 23-table schema (safe to re-run: IF NOT EXISTS everywhere)
        connection.executescript(sql_script)
        cursor = connection.cursor()

        # 1. Seed Roles table if empty (Owner = 1, Staff = 2)
        cursor.execute("SELECT COUNT(*) FROM roles;")
        if cursor.fetchone()[0] == 0:
            cursor.execute("INSERT INTO roles (role_id, role_name) VALUES (1, 'owner'), (2, 'staff');")
            connection.commit()
            print("Roles seeded: 'owner' (ID: 1), 'staff' (ID: 2)")

        # 2. Seed Default Admin user if empty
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
                (default_user, default_email, hashed)
            )
            connection.commit()
            print(f"Default user seeded: '{default_user}' (email: '{default_email}') with role: 'owner'")

        print(f"Database ready: {DB_NAME}")


if __name__ == "__main__":
    initialize_db()