"""
Bookstore Management System
Module: supplier_service.py
Author: Adam Toucheque (Development Team)
Sprint: Sprint 1 (October 6-19, 2026)
Task: S1-T08 - Create supplier management functions (EP-07)

Purpose:
    Business logic for supplier entry, editing, viewing, deactivation/reactivation,
    validation, duplicate detection, authorization, persistence, and change logging.

Authorization decision for Sprint 1:
    * owner: view and manage suppliers
    * staff: view suppliers only

Compatibility:
    The group currently has two supplier-schema variants in circulation:
      - original schema: suppliers.email
      - revised Amanda schema: suppliers.contact_email
    This module detects the available column and works with either structure so it
    can be merged without forcing the rest of Sprint 1 to change schemas first.
"""

from __future__ import annotations

import json
import logging
import re
import sqlite3
from typing import Optional

import auth_service
import database

logger = logging.getLogger("bookstore.suppliers")

# Centralized authorization so the Product Owner can revise permissions later
# without changing every GUI/service function.
PERMISSIONS = {
    "view": {"owner", "staff"},
    "manage": {"owner"},
}

MAX_NAME_LEN = 200
MAX_EMAIL_LEN = 255
MAX_PHONE_LEN = 40

_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")
_EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
_PHONE_ALLOWED_RE = re.compile(r"^[0-9+().\-\s]+$")

_GENERIC_SAVE_ERROR = "Something went wrong saving the supplier. No changes were made."
_GENERIC_READ_ERROR = "Something went wrong loading supplier information."


def _connect():
    return database.get_connection()


def _table_exists(conn, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?;", (table_name,)
    ).fetchone()
    return row is not None


def _columns(conn, table_name: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table_name});").fetchall()}


def _supplier_email_column(conn) -> str:
    cols = _columns(conn, "suppliers")
    if "contact_email" in cols:
        return "contact_email"
    if "email" in cols:
        return "email"
    raise sqlite3.OperationalError("suppliers table does not contain an email column")


def _get_session_role(conn=None) -> Optional[str]:
    """Return current role from session, or resolve role_id against revised schema."""
    user = auth_service.get_current_user() or {}
    role = user.get("role") or user.get("role_name")
    if role:
        return str(role).lower()

    user_id = user.get("user_id")
    if not user_id:
        return None

    own_conn = None
    try:
        if conn is None:
            own_conn = _connect()
            conn = own_conn
        user_cols = _columns(conn, "users")
        if "role" in user_cols:
            row = conn.execute("SELECT role FROM users WHERE user_id=?;", (user_id,)).fetchone()
            return str(row[0]).lower() if row and row[0] else None
        if "role_id" in user_cols and _table_exists(conn, "roles"):
            row = conn.execute(
                "SELECT r.role_name FROM users u JOIN roles r ON r.role_id=u.role_id "
                "WHERE u.user_id=?;",
                (user_id,),
            ).fetchone()
            return str(row[0]).lower() if row and row[0] else None
    finally:
        if own_conn is not None:
            own_conn.close()
    return None


def _authorize(action: str, conn=None):
    user = auth_service.get_current_user() or {}
    user_id = user.get("user_id")
    if not user_id:
        return None, None, "You must be signed in to do that."

    role = _get_session_role(conn)
    if role not in PERMISSIONS[action]:
        logger.warning(
            "Permission denied: user_id=%s role=%s action=%s", user_id, role, action
        )
        return None, role, "You do not have permission to do that."
    return user_id, role, None


# ---------------------------------------------------------------------------
# Validation and normalization
# ---------------------------------------------------------------------------
def _clean_text(raw, field: str, max_len: int, required: bool):
    if raw is None:
        if required:
            return None, f"{field} is required."
        return "", None
    text = str(raw).strip()
    if not text:
        if required:
            return None, f"{field} is required."
        return "", None
    if len(text) > max_len:
        return None, f"{field} must be {max_len} characters or fewer."
    if _CONTROL_CHARS.search(text):
        return None, f"{field} contains characters that are not allowed."
    return text, None


def normalize_name(raw):
    return _clean_text(raw, "Supplier name", MAX_NAME_LEN, True)


def normalize_email(raw):
    value, err = _clean_text(raw, "Email", MAX_EMAIL_LEN, False)
    if err or not value:
        return value, err
    value = value.lower()
    if not _EMAIL_RE.fullmatch(value):
        return None, "Email must be in a valid format, for example name@example.com."
    return value, None


def normalize_phone(raw):
    value, err = _clean_text(raw, "Phone", MAX_PHONE_LEN, False)
    if err or not value:
        return value, err
    if not _PHONE_ALLOWED_RE.fullmatch(value):
        return None, "Phone can contain only numbers, spaces, +, -, parentheses, and periods."
    digits = re.sub(r"\D", "", value)
    if len(digits) < 7 or len(digits) > 15:
        return None, "Phone must contain between 7 and 15 digits."
    return value, None


def _phone_key(value: Optional[str]) -> str:
    return re.sub(r"\D", "", value or "")


def _supplier_json(name, email, phone, active):
    return json.dumps(
        {
            "supplier_name": name,
            "contact_email": email or None,
            "phone": phone or None,
            "active": int(bool(active)),
        },
        sort_keys=True,
    )


# ---------------------------------------------------------------------------
# Audit support
# ---------------------------------------------------------------------------
def _ensure_audit_table(conn):
    """Create the revised supplier audit table when running against the older schema."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS supplier_change_log (
            log_id INTEGER PRIMARY KEY,
            supplier_id INTEGER NOT NULL,
            changed_by INTEGER REFERENCES users(user_id),
            changed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            action VARCHAR(20) NOT NULL CHECK(action IN ('INSERT','UPDATE','DELETE')),
            old_data TEXT,
            new_data TEXT
        );
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_supplier_change_log_supplier_time "
        "ON supplier_change_log(supplier_id, changed_at DESC);"
    )


def _record_or_claim_audit(conn, supplier_id: int, user_id: int, action: str,
                           old_data: Optional[str], new_data: Optional[str]):
    """
    Revised schema triggers insert supplier_change_log rows but cannot know the
    authenticated user. Claim that trigger-created row by filling changed_by.
    When the trigger does not exist (older schema), insert the audit row here.
    """
    _ensure_audit_table(conn)
    row = conn.execute(
        "SELECT log_id FROM supplier_change_log "
        "WHERE supplier_id=? AND action=? AND changed_by IS NULL "
        "ORDER BY log_id DESC LIMIT 1;",
        (supplier_id, action),
    ).fetchone()
    if row:
        conn.execute(
            "UPDATE supplier_change_log SET changed_by=? WHERE log_id=?;",
            (user_id, row[0]),
        )
    else:
        conn.execute(
            "INSERT INTO supplier_change_log "
            "(supplier_id, changed_by, action, old_data, new_data) VALUES (?, ?, ?, ?, ?);",
            (supplier_id, user_id, action, old_data, new_data),
        )


# ---------------------------------------------------------------------------
# Duplicate detection helpers
# ---------------------------------------------------------------------------
def _existing_suppliers(conn, exclude_id=None):
    email_col = _supplier_email_column(conn)
    sql = (
        f"SELECT supplier_id, supplier_name, {email_col} AS email, phone, active "
        "FROM suppliers"
    )
    params = []
    if exclude_id is not None:
        sql += " WHERE supplier_id <> ?"
        params.append(exclude_id)
    return conn.execute(sql + ";", params).fetchall()


def _duplicate_message(conn, name, email, phone, exclude_id=None):
    name_key = name.casefold()
    email_key = (email or "").casefold()
    phone_key = _phone_key(phone)

    for row in _existing_suppliers(conn, exclude_id=exclude_id):
        if (row["supplier_name"] or "").strip().casefold() == name_key:
            return "A supplier with that name already exists."
        if email_key and (row["email"] or "").strip().casefold() == email_key:
            return "A supplier with that email address already exists."
        if phone_key and _phone_key(row["phone"]) == phone_key:
            return "A supplier with that phone number already exists."
    return None


def _row_to_dict(row):
    result = dict(row)
    result["active"] = bool(result["active"])
    result["status"] = "Active" if result["active"] else "Inactive"
    return result


def _parse_supplier_id(supplier_id):
    try:
        value = int(supplier_id)
        if value < 1:
            raise ValueError
        return value, None
    except (TypeError, ValueError):
        return None, "Please select a supplier first."


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def add_supplier(name, email="", phone=""):
    user_id, _, err = _authorize("manage")
    if err:
        return False, err, None

    name, err = normalize_name(name)
    if err:
        return False, err, None
    email, err = normalize_email(email)
    if err:
        return False, err, None
    phone, err = normalize_phone(phone)
    if err:
        return False, err, None

    conn = None
    try:
        conn = _connect()
        email_col = _supplier_email_column(conn)
        with conn:
            duplicate = _duplicate_message(conn, name, email, phone)
            if duplicate:
                return False, duplicate, None

            cur = conn.execute(
                f"INSERT INTO suppliers (supplier_name, {email_col}, phone, active) "
                "VALUES (?, ?, ?, 1);",
                (name, email or None, phone or None),
            )
            supplier_id = cur.lastrowid
            _record_or_claim_audit(
                conn, supplier_id, user_id, "INSERT", None,
                _supplier_json(name, email, phone, True),
            )
        logger.info("Supplier added: supplier_id=%s by user_id=%s", supplier_id, user_id)
        return True, f'"{name}" was added as a supplier.', supplier_id
    except sqlite3.IntegrityError:
        logger.exception("Integrity error adding supplier name=%r", name)
        return False, "That supplier conflicts with an existing supplier record.", None
    except sqlite3.Error:
        logger.exception("Database error adding supplier")
        return False, _GENERIC_SAVE_ERROR, None
    finally:
        if conn is not None:
            conn.close()


def update_supplier(supplier_id, name, email="", phone=""):
    user_id, _, err = _authorize("manage")
    if err:
        return False, err, None
    supplier_id, err = _parse_supplier_id(supplier_id)
    if err:
        return False, err, None

    name, err = normalize_name(name)
    if err:
        return False, err, None
    email, err = normalize_email(email)
    if err:
        return False, err, None
    phone, err = normalize_phone(phone)
    if err:
        return False, err, None

    conn = None
    try:
        conn = _connect()
        email_col = _supplier_email_column(conn)
        with conn:
            old = conn.execute(
                f"SELECT supplier_id, supplier_name, {email_col} AS email, phone, active "
                "FROM suppliers WHERE supplier_id=?;",
                (supplier_id,),
            ).fetchone()
            if not old:
                return False, "The selected supplier could not be found.", None

            duplicate = _duplicate_message(conn, name, email, phone, exclude_id=supplier_id)
            if duplicate:
                return False, duplicate, None

            conn.execute(
                f"UPDATE suppliers SET supplier_name=?, {email_col}=?, phone=? "
                "WHERE supplier_id=?;",
                (name, email or None, phone or None, supplier_id),
            )
            _record_or_claim_audit(
                conn,
                supplier_id,
                user_id,
                "UPDATE",
                _supplier_json(old["supplier_name"], old["email"], old["phone"], old["active"]),
                _supplier_json(name, email, phone, old["active"]),
            )
        logger.info("Supplier updated: supplier_id=%s by user_id=%s", supplier_id, user_id)
        return True, f'"{name}" was updated.', supplier_id
    except sqlite3.IntegrityError:
        logger.exception("Integrity error updating supplier_id=%s", supplier_id)
        return False, "That supplier conflicts with an existing supplier record.", None
    except sqlite3.Error:
        logger.exception("Database error updating supplier_id=%s", supplier_id)
        return False, _GENERIC_SAVE_ERROR, None
    finally:
        if conn is not None:
            conn.close()


def set_supplier_active(supplier_id, active: bool):
    user_id, _, err = _authorize("manage")
    if err:
        return False, err, None
    supplier_id, err = _parse_supplier_id(supplier_id)
    if err:
        return False, err, None

    target = 1 if active else 0
    conn = None
    try:
        conn = _connect()
        email_col = _supplier_email_column(conn)
        with conn:
            row = conn.execute(
                f"SELECT supplier_id, supplier_name, {email_col} AS email, phone, active "
                "FROM suppliers WHERE supplier_id=?;",
                (supplier_id,),
            ).fetchone()
            if not row:
                return False, "The selected supplier could not be found.", None
            if int(row["active"]) == target:
                state = "active" if active else "inactive"
                return False, f"That supplier is already {state}.", None

            conn.execute("UPDATE suppliers SET active=? WHERE supplier_id=?;", (target, supplier_id))
            _record_or_claim_audit(
                conn,
                supplier_id,
                user_id,
                "UPDATE",
                _supplier_json(row["supplier_name"], row["email"], row["phone"], row["active"]),
                _supplier_json(row["supplier_name"], row["email"], row["phone"], target),
            )
        action = "reactivated" if active else "deactivated"
        logger.info("Supplier %s: supplier_id=%s by user_id=%s", action, supplier_id, user_id)
        return True, f'"{row["supplier_name"]}" was {action}.', supplier_id
    except sqlite3.Error:
        logger.exception("Database error changing supplier active state supplier_id=%s", supplier_id)
        return False, _GENERIC_SAVE_ERROR, None
    finally:
        if conn is not None:
            conn.close()


def deactivate_supplier(supplier_id):
    return set_supplier_active(supplier_id, False)


def reactivate_supplier(supplier_id):
    return set_supplier_active(supplier_id, True)


def get_supplier(supplier_id):
    _, _, err = _authorize("view")
    if err:
        return False, err, None
    supplier_id, err = _parse_supplier_id(supplier_id)
    if err:
        return False, err, None

    conn = None
    try:
        conn = _connect()
        email_col = _supplier_email_column(conn)
        row = conn.execute(
            f"SELECT supplier_id, supplier_name, {email_col} AS email, phone, active "
            "FROM suppliers WHERE supplier_id=?;",
            (supplier_id,),
        ).fetchone()
        if not row:
            return False, "The selected supplier could not be found.", None
        return True, "Supplier loaded.", _row_to_dict(row)
    except sqlite3.Error:
        logger.exception("Database error loading supplier_id=%s", supplier_id)
        return False, _GENERIC_READ_ERROR, None
    finally:
        if conn is not None:
            conn.close()


def list_suppliers(filter_text="", include_inactive=False):
    _, _, err = _authorize("view")
    if err:
        return False, err, None

    text = (str(filter_text).strip() if filter_text is not None else "")
    if len(text) > 255 or _CONTROL_CHARS.search(text):
        return False, "Filter text is not valid.", None

    conn = None
    try:
        conn = _connect()
        email_col = _supplier_email_column(conn)
        sql = (
            f"SELECT supplier_id, supplier_name, {email_col} AS email, phone, active "
            "FROM suppliers WHERE 1=1"
        )
        params = []
        if not include_inactive:
            sql += " AND active=1"
        if text:
            escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            pattern = f"%{escaped}%"
            sql += (
                f" AND (supplier_name LIKE ? ESCAPE '\\' COLLATE NOCASE "
                f"OR COALESCE({email_col}, '') LIKE ? ESCAPE '\\' COLLATE NOCASE "
                "OR COALESCE(phone, '') LIKE ? ESCAPE '\\')"
            )
            params.extend([pattern, pattern, pattern])
        sql += " ORDER BY active DESC, supplier_name COLLATE NOCASE, supplier_id;"
        rows = conn.execute(sql, params).fetchall()
        return True, f"{len(rows)} supplier(s) found.", [_row_to_dict(r) for r in rows]
    except sqlite3.Error:
        logger.exception("Database error listing suppliers")
        return False, _GENERIC_READ_ERROR, None
    finally:
        if conn is not None:
            conn.close()


def get_change_history(supplier_id, limit=25):
    _, _, err = _authorize("view")
    if err:
        return False, err, None
    supplier_id, err = _parse_supplier_id(supplier_id)
    if err:
        return False, err, None
    try:
        limit = max(1, min(int(limit), 100))
    except (TypeError, ValueError):
        limit = 25

    conn = None
    try:
        conn = _connect()
        _ensure_audit_table(conn)
        user_cols = _columns(conn, "users")
        username_col = "username" if "username" in user_cols else None
        if username_col:
            rows = conn.execute(
                "SELECT l.log_id, l.supplier_id, l.changed_by, l.changed_at, l.action, "
                "l.old_data, l.new_data, u.username "
                "FROM supplier_change_log l LEFT JOIN users u ON u.user_id=l.changed_by "
                "WHERE l.supplier_id=? ORDER BY l.log_id DESC LIMIT ?;",
                (supplier_id, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT log_id, supplier_id, changed_by, changed_at, action, old_data, new_data, "
                "NULL AS username FROM supplier_change_log "
                "WHERE supplier_id=? ORDER BY log_id DESC LIMIT ?;",
                (supplier_id, limit),
            ).fetchall()
        return True, f"{len(rows)} change(s) found.", [dict(r) for r in rows]
    except sqlite3.Error:
        logger.exception("Database error loading supplier history")
        return False, _GENERIC_READ_ERROR, None
    finally:
        if conn is not None:
            conn.close()


def can_manage_suppliers():
    """GUI-friendly permission check; service functions still enforce authorization."""
    try:
        with _connect() as conn:
            return _get_session_role(conn) in PERMISSIONS["manage"]
    except sqlite3.Error:
        return False
