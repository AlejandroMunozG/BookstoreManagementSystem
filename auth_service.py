"""
Bookstore Management System
Module: auth_service.py
Author: Alejandro Munoz Garcia (Scrum Master)
Sprint: Sprint 1 (October 6–19, 2026)
Description: Business logic for authenticating users, managing active
             sessions, and enforcing role-based permissions.
"""

import database

# tracks the currently logged-in user in memory
current_session = {
    "user_id": None,
    "username": None,
    "role": None
}

# verifies credentials against the database and returns "success: bool, role: str or None, message: str"
def authenticate(username: str, password: str):
    clean_user = username.strip() if username else ""
    clean_pass = password.strip() if password else ""

    if not clean_user or not clean_pass:
        return False, None, "Username and password cannot be blank."

    # hashes the pw just like how it does on the db
    hashed_input = database.hash_password(clean_pass)

    with database.get_connection() as connection:
        cursor = connection.cursor()
        # Parameterized query with '?' blocks SQL injection
        cursor.execute(
            "SELECT user_id, username, role, active FROM users WHERE username = ? AND password_hash = ?;",
            (clean_user, hashed_input)
        )
        user_row = cursor.fetchone()

        # if it doesn't match any db records returns generic error
        if not user_row:
            return False,None, "Invalid username or password."

        # checks if user is marked active
        if user_row["active"] != 1:
            return False,None, "Account is deactivated. Contact store owner."

        # logs if login is successful
        current_session["user_id"] = user_row["user_id"]
        current_session["username"] = user_row["username"]
        current_session["role"] = user_row["role"]

        return True, user_row["role"], "Login successful."

# wipes the active user session
def logout():
    current_session["user_id"] = None
    current_session["username"] = None
    current_session["role"] = None
    print("User logout successfully")

# returns currently logged-in user's info
def get_current_user():
    return current_session

# checks script is working
if __name__ == "__main__":
    print("--- Testing Wrong Password ---")
    success, role, msg = authenticate("admin", "wrongpassword")
    print(f"Result: {success} | Message: {msg}")

    print("\n--- Testing Correct Password ---")
    success, role, msg = authenticate("admin", "admin123")
    print(f"Result: {success} | Role: {role} | Message: {msg}")
    print(f"Current Session: {get_current_user()}")

    print("\n--- Testing Logout ---")
    logout()
    print(f"Session after logout: {get_current_user()}")