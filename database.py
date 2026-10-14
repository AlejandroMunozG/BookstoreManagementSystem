"""
Bookstore Management System
Module: database.py
Author: Alejandro Munoz Garcia (Scrum Master)
Sprint: Sprint 1 (October 6–19, 2026)
Description: Manages SQLite database connections, schema initialization,
             and default administrative account seeding.
"""

import sqlite3
import os
import hashlib

# sets DB name & connects to Amanda's DB
DB_NAME = "bookstore.db"
SCHEMA_FILE = "schema.sql"

# helper func that creates the connection to the DB
def get_connection():
    connection = sqlite3.connect(DB_NAME)

    # enables foreign keys since by default they're OFF
    connection.execute("PRAGMA foreign_keys = ON;")

    # allows accessing query results by column name (e.g., row['title']) instead of index (row[0])
    connection.row_factory = sqlite3.Row
    return connection

# encrypts passwords using SHA-256 so the passwords aren't plaintext
def hash_password(password):
    return hashlib.sha256(password.encode("utf-8")).hexdigest()



# reads SQL file and makes the "table"
def initialize_db():

    # checks if the DB schematic file is present
    if not os.path.exists((SCHEMA_FILE)):
        print(f"Error: Could not find {SCHEMA_FILE}")
        return

    with get_connection() as connection:
        with open(SCHEMA_FILE, "r") as f:
            sql_script = f.read()

            # executes all create tables into one
            connection.executescript(sql_script)

            # lines 41 - 55 creates a admin user if none are in the DB.
            cursor = connection.cursor()
            cursor.execute("SELECT COUNT(*) FROM users;")
            user_count = cursor.fetchone()[0]

            if user_count == 0:
                default_user = "admin"
                default_pass = "admin123"
                hashed = hash_password(default_pass)

                # uses '?' placeholders (parameterized query) to prevent SQL injection
                cursor.execute(
                    "INSERT INTO users (username, password_hash, role, active) VALUES (?, ?, 'owner', 1);",
                    (default_user, hashed)
                )
                connection.commit()
                print(f"Default user seeded: '{default_user}' (password: '{default_pass}') with role: 'owner'")

            print("Database Initialized and tables created successfully!")

# checks script is working
if __name__ == "__main__":
    initialize_db()