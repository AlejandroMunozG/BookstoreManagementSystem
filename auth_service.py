"""
Bookstore Management System
Module: auth_service.py
Author: Alejandro Munoz Garcia (Scrum Master)
Sprint: Sprint 1 (October 6–19, 2026)
Description: Business logic for authenticating users, managing active
             sessions, and enforcing role-based permissions (Updated for RBAC).
"""

import database

current_session = {
    "user_id": None,
    "username": None,
    "email": None,
    "role": None
}


def authenticate(username: str, password: str):
    clean_user = username.strip() if username else ""
    clean_pass = password.strip() if password else ""

    if not clean_user or not clean_pass:
        return False, None, "Username and password cannot be blank."

    hashed_input = database.hash_password(clean_pass)

    with database.get_connection() as connection:
        cursor = connection.cursor()
        # Joins with roles table to fetch role_name
        cursor.execute(
            """
            SELECT u.user_id, u.username, u.email, r.role_name AS role, u.active 
            FROM users u
            JOIN roles r ON u.role_id = r.role_id
            WHERE u.username = ? AND u.password_hash = ?;
            """,
            (clean_user, hashed_input)
        )
        user_row = cursor.fetchone()

        if not user_row:
            return False, None, "Invalid username or password."

        if user_row["active"] != 1:
            return False, None, "Account is deactivated. Contact store owner."

        # Save session
        current_session["user_id"] = user_row["user_id"]
        current_session["username"] = user_row["username"]
        current_session["email"] = user_row["email"]
        current_session["role"] = user_row["role"]

        return True, user_row["role"], "Login successful."


def logout():
    current_session["user_id"] = None
    current_session["username"] = None
    current_session["email"] = None
    current_session["role"] = None
    print("User logged out successfully.")


def get_current_user():
    return current_session


if __name__ == "__main__":
    print("--- Testing Wrong Password ---")
    success, _, msg = authenticate("admin", "wrongpassword")
    print(f"Result: {success} | Message: {msg}")

    print("\n--- Testing Correct Password ---")
    success, role, msg = authenticate("admin", "admin123")
    print(f"Result: {success} | Role: {role} | Message: {msg}")
    print(f"Current Session: {get_current_user()}")

    print("\n--- Testing Logout ---")
    logout()
    print(f"Session after logout: {get_current_user()}")