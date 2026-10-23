"""
Bookstore Management System
Module: auth_service.py
Author: Alejandro Munoz Garcia (Scrum Master)
Sprint: Sprint 1 (October 6–19, 2026)
Task: S1-T10 (EP-13) - Shared input-validation, error-handling, and security logging.
Description: Business logic for authenticating users, managing active
             sessions, enforcing RBAC, and writing audit logs to security.log.
"""

import database
import time
import logging

SESSION_TIMEOUT_SECONDS = 30 * 60

# Configure security audit logging for S1-T10
logging.basicConfig(
    filename="security.log",
    level=logging.INFO,
    format="%(asctime)s - SECURITY - %(levelname)s - %(message)s"
)
logger = logging.getLogger("bookstore.auth")

current_session = {
    "user_id": None,
    "username": None,
    "email": None,
    "role": None,
    "last_activity": None
}


def authenticate(username: str, password: str):
    clean_user = username.strip() if username else ""
    clean_pass = password.strip() if password else ""

    if not clean_user or not clean_pass:
        logger.warning("Authentication failed: empty username or password submitted.")
        return False, None, "Username and password cannot be blank."

    hashed_input = database.hash_password(clean_pass)

    try:
        with database.get_connection() as connection:
            cursor = connection.cursor()
            # Parameterized query with '?' strictly prevents SQL injection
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

            # Generic error message to prevent username enumeration attacks
            if not user_row:
                logger.warning(f"Failed login attempt for username: '{clean_user}'")
                return False, None, "Invalid username or password."

            if user_row["active"] != 1:
                logger.warning(f"Login attempt by deactivated account: '{clean_user}' (user_id={user_row['user_id']})")
                return False, None, "Account is deactivated. Contact store owner."

            # Save session
            current_session["user_id"] = user_row["user_id"]
            current_session["username"] = user_row["username"]
            current_session["email"] = user_row["email"]
            current_session["role"] = user_row["role"]
            current_session["last_activity"] = time.monotonic()

            logger.info(f"Successful login: username='{clean_user}', role='{user_row['role']}', user_id={user_row['user_id']}")
            return True, user_row["role"], "Login successful."

    except Exception as exc:
        logger.exception(f"Database error during authentication: {exc}")
        return False, None, "Could not sign in right now. Please try again later."


def logout():
    username = current_session.get("username")
    if username:
        logger.info(f"User logged out: username='{username}'")
    current_session["user_id"] = None
    current_session["username"] = None
    current_session["email"] = None
    current_session["role"] = None
    current_session["last_activity"] = None
    print("User logged out successfully.")


def session_is_active(touch=True):
    """Expire idle sessions; optional touch refreshes activity on user action."""
    if current_session.get("user_id") is None:
        return False
    last = current_session.get("last_activity")
    now = time.monotonic()
    if last is None:
        current_session["last_activity"] = now
        return True
    if now - last >= SESSION_TIMEOUT_SECONDS:
        username = current_session.get("username")
        logger.info(f"Session expired due to inactivity: username='{username}'")
        logout()
        return False
    if touch:
        current_session["last_activity"] = now
    return True


def get_current_user():
    session_is_active(touch=False)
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