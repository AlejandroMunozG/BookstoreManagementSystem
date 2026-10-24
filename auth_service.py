"""
Bookstore Management System
Module: auth_service.py
Author: Alejandro Munoz Garcia (Scrum Master)
Sprint: Sprint 1 & Sprint 2 (October 6–November 2, 2026)
Tasks:
  - S1-T03 (EP-02): Login/logout workflow & session management
  - S1-T10 (EP-13): Parameterized queries, safe error messages, and security logging
  - S2-T01 (EP-03): Roles & server-side authorization checks
  - S2-T06 (EP-14): Audit logging integration
"""

from __future__ import annotations

import logging
import re
import sqlite3
import time

import audit_service
import database

SESSION_TIMEOUT_SECONDS = 30 * 60

# Configure security audit logging
LOG_FILE = "security.log"
logging.basicConfig(
    filename=LOG_FILE,
    level=logging.INFO,
    format="%(asctime)s - SECURITY - %(levelname)s - %(message)s",
)
logger = logging.getLogger("bookstore.auth")

# Centralized role-based permission matrix (EP-03 / S2-T01)
ROLE_PERMISSIONS = {
    "owner": {
        "inventory.view",
        "inventory.edit",
        "inventory.deactivate",
        "catalog.search",
        "sales.process",
        "sales.view",
        "suppliers.view",
        "suppliers.manage",
        "supplier_orders.view",
        "supplier_orders.manage",
        "special_orders.use",
        "reports.inventory",
        "reports.orders",
        "reports.sales",
        "users.manage",
        "roles.manage",
        "audit.view",
        "backup.manage",
    },
    "staff": {
        "inventory.view",
        "inventory.edit",
        "catalog.search",
        "sales.process",
        "sales.view",
        "suppliers.view",
        "supplier_orders.view",
        "special_orders.use",
    },
}

_EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
_USERNAME_RE = re.compile(r"^[a-zA-Z0-9_.-]{3,50}$")

current_session = {
    "user_id": None,
    "username": None,
    "email": None,
    "role": None,
    "last_activity": None,
}


def _write_file_log(level: str, message: str) -> None:
    """Ensures security.log always receives the formatted entry directly."""
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            ts = time.strftime("%Y-%m-%d %H:%M:%S")
            f.write(f"{ts} - SECURITY - {level.upper()} - {message}\n")
    except OSError:
        pass


def authenticate(username: str, password: str):
    clean_user = username.strip() if username else ""
    clean_pass = password.strip() if password else ""

    if not clean_user or not clean_pass:
        msg = "Authentication failed: empty username or password submitted."
        logger.warning(msg)
        _write_file_log("WARNING", msg)
        audit_service.log_event(
            "AUTH", "LOGIN_FAILED", "Blank username or password submitted", result="FAILURE"
        )
        return False, None, "Username and password cannot be blank."

    hashed_input = database.hash_password(clean_pass)

    connection = None
    try:
        connection = database.get_connection()
        cursor = connection.cursor()
        cursor.execute(
            """
            SELECT u.user_id, u.username, u.email, r.role_name AS role, u.active 
            FROM users u
            JOIN roles r ON u.role_id = r.role_id
            WHERE u.username = ? AND u.password_hash = ?;
            """,
            (clean_user, hashed_input),
        )
        user_row = cursor.fetchone()

        if not user_row:
            warn_msg = f"Failed login attempt for username: '{clean_user}'"
            logger.warning(warn_msg)
            _write_file_log("WARNING", warn_msg)
            audit_service.log_event(
                "AUTH",
                "LOGIN_FAILED",
                f"Invalid credentials for username '{clean_user}'",
                result="FAILURE",
                actor_username=clean_user,
                conn=connection,
            )
            connection.commit()
            return False, None, "Invalid username or password."

        if user_row["active"] != 1:
            warn_msg = f"Login attempt by deactivated account: '{clean_user}' (user_id={user_row['user_id']})"
            logger.warning(warn_msg)
            _write_file_log("WARNING", warn_msg)
            audit_service.log_event(
                "AUTH",
                "LOGIN_DEACTIVATED",
                f"Deactivated user '{clean_user}' attempted sign-in",
                result="DENIED",
                actor_user_id=user_row["user_id"],
                actor_username=clean_user,
                conn=connection,
            )
            connection.commit()
            return False, None, "Account is deactivated. Contact store owner."

        # Save session (role is loaded at login time; role changes apply on next session per EP-03)
        current_session["user_id"] = user_row["user_id"]
        current_session["username"] = user_row["username"]
        current_session["email"] = user_row["email"]
        current_session["role"] = str(user_row["role"]).lower()
        current_session["last_activity"] = time.monotonic()

        info_msg = (
            f"Successful login: username='{clean_user}', "
            f"role='{current_session['role']}', user_id={user_row['user_id']}"
        )
        logger.info(info_msg)
        _write_file_log("INFO", info_msg)
        audit_service.log_event(
            "AUTH",
            "LOGIN_SUCCESS",
            f"Signed in with role '{current_session['role']}'",
            result="SUCCESS",
            actor_user_id=user_row["user_id"],
            actor_username=clean_user,
            conn=connection,
        )
        connection.commit()
        return True, current_session["role"], "Login successful."

    except Exception as exc:
        logger.exception(f"Database error during authentication: {exc}")
        return False, None, "Could not sign in right now. Please try again later."
    finally:
        if connection is not None:
            connection.close()


def logout():
    uid = current_session.get("user_id")
    username = current_session.get("username")
    if username:
        info_msg = f"User logged out: username='{username}'"
        logger.info(info_msg)
        _write_file_log("INFO", info_msg)
        audit_service.log_event(
            "AUTH",
            "LOGOUT",
            f"User '{username}' signed out",
            result="SUCCESS",
            actor_user_id=uid,
            actor_username=username,
        )
    current_session["user_id"] = None
    current_session["username"] = None
    current_session["email"] = None
    current_session["role"] = None
    current_session["last_activity"] = None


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
        uid = current_session.get("user_id")
        username = current_session.get("username")
        info_msg = f"Session expired due to inactivity: username='{username}'"
        logger.info(info_msg)
        _write_file_log("INFO", info_msg)
        audit_service.log_event(
            "AUTH",
            "SESSION_TIMEOUT",
            f"Idle session expired for '{username}'",
            result="SUCCESS",
            actor_user_id=uid,
            actor_username=username,
        )
        logout()
        return False
    if touch:
        current_session["last_activity"] = now
    return True


def get_current_user():
    session_is_active(touch=False)
    return current_session


# ---------------------------------------------------------------------------
# S2-T01 (EP-03): Server-Side Role & Permission Authorization
# ---------------------------------------------------------------------------
def has_permission(permission_code: str) -> bool:
    """Returns True if the active session user is permitted to perform permission_code."""
    if not session_is_active(touch=False):
        return False
    role = str(current_session.get("role") or "").lower()
    code = str(permission_code or "").strip().lower()
    uid = current_session.get("user_id")

    conn = None
    try:
        conn = database.get_connection()
        row = conn.execute(
            """
            SELECT up.allowed
            FROM user_permissions up
            JOIN permissions p ON p.permission_id = up.permission_id
            WHERE up.user_id = ? AND LOWER(p.permission_code) = ?;
            """,
            (uid, code),
        ).fetchone()
        if row is not None:
            return bool(row["allowed"])
    except sqlite3.Error:
        pass
    finally:
        if conn is not None:
            conn.close()

    allowed_set = ROLE_PERMISSIONS.get(role, set())
    return code in allowed_set


def authorize_action(permission_code: str) -> tuple[bool, str]:
    """
    Server-side authorization gate for S2-T01 (EP-03).
    Verifies active session and role permission; logs access violations when denied.
    """
    if not session_is_active(touch=True):
        audit_service.log_event(
            "ACCESS_DENIED",
            "UNAUTHENTICATED_ACCESS",
            f"Unauthenticated attempt to perform '{permission_code}'",
            result="DENIED",
        )
        return False, "You must be signed in to perform this action."

    if has_permission(permission_code):
        return True, ""

    uid = current_session.get("user_id")
    username = current_session.get("username")
    role = current_session.get("role")
    warn_msg = (
        f"Access violation: user='{username}' (role='{role}') denied permission '{permission_code}'"
    )
    logger.warning(warn_msg)
    _write_file_log("WARNING", warn_msg)
    audit_service.log_event(
        "ACCESS_DENIED",
        "PERMISSION_DENIED",
        f"Role '{role}' denied action '{permission_code}'",
        result="DENIED",
        actor_user_id=uid,
        actor_username=username,
    )
    return False, f"Access denied: '{permission_code}' requires owner/administrator privileges."


def get_role_permissions_matrix() -> dict[str, list[str]]:
    """Returns sorted permission lists for each role for UI display and documentation."""
    return {role: sorted(perms) for role, perms in ROLE_PERMISSIONS.items()}


# ---------------------------------------------------------------------------
# S2-T01 (EP-03): User & Role Administration (Owner Only)
# ---------------------------------------------------------------------------
def list_users() -> tuple[bool, str, list[dict]]:
    """Lists all user accounts and their assigned roles (Owner only)."""
    ok, msg = authorize_action("users.manage")
    if not ok:
        return False, msg, []

    conn = None
    try:
        conn = database.get_connection()
        rows = conn.execute(
            """
            SELECT u.user_id, u.username, u.email, r.role_name AS role, u.active
            FROM users u
            JOIN roles r ON r.role_id = u.role_id
            ORDER BY u.user_id ASC;
            """
        ).fetchall()
        data = []
        for r in rows:
            d = dict(r)
            d["active"] = bool(d["active"])
            d["status"] = "Active" if d["active"] else "Inactive"
            data.append(d)
        return True, f"{len(data)} user(s) loaded.", data
    except sqlite3.Error:
        logger.exception("Error listing users")
        return False, "Could not load user accounts.", []
    finally:
        if conn is not None:
            conn.close()


def create_user(username: str, email: str, password: str, role_name: str = "staff") -> tuple[bool, str, int | None]:
    """Creates a new bookstore user with the specified role (Owner only)."""
    ok, msg = authorize_action("users.manage")
    if not ok:
        return False, msg, None

    clean_user = str(username or "").strip()
    clean_email = str(email or "").strip().lower()
    clean_pass = str(password or "").strip()
    clean_role = str(role_name or "").strip().lower()

    if not _USERNAME_RE.fullmatch(clean_user):
        return False, "Username must be 3–50 characters (letters, numbers, ., _, -).", None
    if not _EMAIL_RE.fullmatch(clean_email):
        return False, "Enter a valid email address (e.g., staff@bookstore.com).", None
    if len(clean_pass) < 6:
        return False, "Password must be at least 6 characters long.", None
    if clean_role not in ("owner", "staff"):
        return False, "Role must be 'owner' or 'staff'.", None

    pwd_hash = database.hash_password(clean_pass)
    actor_id = current_session.get("user_id")
    actor_name = current_session.get("username")

    conn = None
    try:
        conn = database.get_connection()
        role_row = conn.execute(
            "SELECT role_id FROM roles WHERE LOWER(role_name) = ?;", (clean_role,)
        ).fetchone()
        if not role_row:
            return False, f"Role '{clean_role}' does not exist in database.", None

        cur = conn.execute(
            """
            INSERT INTO users (role_id, username, email, password_hash, active)
            VALUES (?, ?, ?, ?, 1);
            """,
            (role_row["role_id"], clean_user, clean_email, pwd_hash),
        )
        new_uid = int(cur.lastrowid)
        audit_service.log_event(
            "ROLE_CHANGE",
            "USER_CREATED",
            f"Created user '{clean_user}' (id={new_uid}) with role '{clean_role}'",
            result="SUCCESS",
            actor_user_id=actor_id,
            actor_username=actor_name,
            conn=conn,
        )
        conn.commit()
        return True, f"User '{clean_user}' created with role '{clean_role}'.", new_uid
    except sqlite3.IntegrityError:
        return False, "A user with that username or email already exists.", None
    except sqlite3.Error:
        logger.exception("Database error creating user")
        return False, "Could not create user account.", None
    finally:
        if conn is not None:
            conn.close()


def update_user_role(target_user_id: int, new_role_name: str) -> tuple[bool, str]:
    """
    Changes a user's assigned role between 'owner' and 'staff' (Owner only).
    Per EP-03 criterion 5, role changes take effect on the target user's next authenticated session.
    """
    ok, msg = authorize_action("roles.manage")
    if not ok:
        return False, msg

    try:
        target_id = int(target_user_id)
    except (TypeError, ValueError):
        return False, "Select a valid user account."

    clean_role = str(new_role_name or "").strip().lower()
    if clean_role not in ("owner", "staff"):
        return False, "Role must be 'owner' or 'staff'."

    actor_id = current_session.get("user_id")
    actor_name = current_session.get("username")

    conn = None
    try:
        conn = database.get_connection()
        user_row = conn.execute(
            """
            SELECT u.user_id, u.username, r.role_name AS current_role, u.active
            FROM users u JOIN roles r ON r.role_id = u.role_id
            WHERE u.user_id = ?;
            """,
            (target_id,),
        ).fetchone()
        if not user_row:
            return False, "Selected user account was not found."

        old_role = str(user_row["current_role"]).lower()
        if old_role == clean_role:
            return False, f"User '{user_row['username']}' already has the '{clean_role}' role."

        # Prevent demoting the last active owner
        if old_role == "owner" and clean_role != "owner" and user_row["active"] == 1:
            owner_count = conn.execute(
                """
                SELECT COUNT(*) FROM users u
                JOIN roles r ON r.role_id = u.role_id
                WHERE LOWER(r.role_name) = 'owner' AND u.active = 1;
                """
            ).fetchone()[0]
            if owner_count <= 1:
                return False, "Cannot demote the last active owner account."

        role_row = conn.execute(
            "SELECT role_id FROM roles WHERE LOWER(role_name) = ?;", (clean_role,)
        ).fetchone()
        conn.execute(
            "UPDATE users SET role_id = ? WHERE user_id = ?;",
            (role_row["role_id"], target_id),
        )
        audit_service.log_event(
            "ROLE_CHANGE",
            "ROLE_UPDATED",
            f"Changed role for '{user_row['username']}' (id={target_id}) from '{old_role}' to '{clean_role}'",
            result="SUCCESS",
            actor_user_id=actor_id,
            actor_username=actor_name,
            conn=conn,
        )
        conn.commit()
        return (
            True,
            f"Updated '{user_row['username']}' role to '{clean_role}' (effective on next sign-in).",
        )
    except sqlite3.Error:
        logger.exception("Database error updating user role")
        return False, "Could not update user role."
    finally:
        if conn is not None:
            conn.close()


def set_user_active(target_user_id: int, active: bool) -> tuple[bool, str]:
    """Activates or deactivates a user account (Owner only)."""
    ok, msg = authorize_action("users.manage")
    if not ok:
        return False, msg

    try:
        target_id = int(target_user_id)
    except (TypeError, ValueError):
        return False, "Select a valid user account."

    target_state = 1 if active else 0
    actor_id = current_session.get("user_id")
    actor_name = current_session.get("username")

    conn = None
    try:
        conn = database.get_connection()
        user_row = conn.execute(
            """
            SELECT u.user_id, u.username, r.role_name AS role, u.active
            FROM users u JOIN roles r ON r.role_id = u.role_id
            WHERE u.user_id = ?;
            """,
            (target_id,),
        ).fetchone()
        if not user_row:
            return False, "Selected user account was not found."

        if int(user_row["active"]) == target_state:
            label = "active" if active else "inactive"
            return False, f"User '{user_row['username']}' is already {label}."

        if not active and str(user_row["role"]).lower() == "owner":
            owner_count = conn.execute(
                """
                SELECT COUNT(*) FROM users u
                JOIN roles r ON r.role_id = u.role_id
                WHERE LOWER(r.role_name) = 'owner' AND u.active = 1;
                """
            ).fetchone()[0]
            if owner_count <= 1:
                return False, "Cannot deactivate the last active owner account."

        conn.execute(
            "UPDATE users SET active = ? WHERE user_id = ?;",
            (target_state, target_id),
        )
        verb = "activated" if active else "deactivated"
        audit_service.log_event(
            "ROLE_CHANGE",
            "USER_STATUS_CHANGED",
            f"Account '{user_row['username']}' (id={target_id}) {verb}",
            result="SUCCESS",
            actor_user_id=actor_id,
            actor_username=actor_name,
            conn=conn,
        )
        conn.commit()
        return True, f"User '{user_row['username']}' has been {verb}."
    except sqlite3.Error:
        logger.exception("Database error changing user status")
        return False, "Could not update user status."
    finally:
        if conn is not None:
            conn.close()