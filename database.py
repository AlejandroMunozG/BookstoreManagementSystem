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
import hashlib

DB_NAME = "bookstore.db"
SCHEMA_FILE = "schema.sql"


def get_connection():
    connection = sqlite3.connect(DB_NAME)
    connection.execute("PRAGMA foreign_keys = ON;")
    connection.row_factory = sqlite3.Row
    return connection


def hash_password(password):
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


def initialize_db():
    if not os.path.exists(SCHEMA_FILE):
        print(f"Error: Could not find {SCHEMA_FILE}")
        return

    with get_connection() as connection:
        with open(SCHEMA_FILE, "r") as f:
            sql_script = f.read()

        # Executes the 23-table schema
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

        print("Database Initialized and all 23 tables created successfully!")


if __name__ == "__main__":
    initialize_db()