"""Bookstore Management System - Sprint 2 customer special orders (S2-T02)."""
from __future__ import annotations

from datetime import date
import logging
import re
import sqlite3
from typing import Optional

import auth_service
import database
import validators

logger = logging.getLogger("bookstore.special_orders")

ALLOWED_ROLES = {"owner", "staff"}
MAX_TEXT = 255
MAX_NOTES = 1000
MAX_QTY = 1_000_000
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
_PHONE_RE = re.compile(r"^[0-9()+.\-\s]{7,40}$")

# The Sprint 1 schema already has equivalent states with different internal names.
DISPLAY_TO_DB = {
    "Requested": "requested",
    "Ordered": "ordered",
    "Received": "partially_received",
    "Notified": "ready_for_pickup",
    "Fulfilled": "completed",
    "Cancelled": "cancelled",
}
DB_TO_DISPLAY = {v: k for k, v in DISPLAY_TO_DB.items()}
STATUS_ORDER = ["Requested", "Ordered", "Received", "Notified", "Fulfilled", "Cancelled"]

_ALLOWED_TRANSITIONS = {
    "requested": {"ordered", "cancelled"},
    "ordered": {"partially_received", "cancelled"},
    "partially_received": {"ready_for_pickup", "cancelled"},
    "ready_for_pickup": {"completed", "cancelled"},
    "completed": set(),
    "cancelled": set(),
}


def _connect():
    return database.get_connection()


def _current_role() -> Optional[str]:
    user = auth_service.get_current_user() or {}
    role = user.get("role")
    return str(role).lower() if role else None


def _authorize():
    user = auth_service.get_current_user() or {}
    user_id = user.get("user_id")
    role = _current_role()
    if not user_id:
        return None, "You must be signed in to use customer special orders."
    if role not in ALLOWED_ROLES:
        logger.warning("Special-order access denied user_id=%s role=%s", user_id, role)
        return None, "You do not have permission to use customer special orders."
    return int(user_id), None


def _clean_text(value, label, required=True, max_len=MAX_TEXT):
    text = "" if value is None else str(value).strip()
    if required and not text:
        return None, f"{label} is required."
    if len(text) > max_len:
        return None, f"{label} must be {max_len} characters or fewer."
    if _CONTROL_CHARS.search(text):
        return None, f"{label} contains characters that are not allowed."
    return text, None


def _positive_int(value, label="Quantity"):
    if isinstance(value, bool):
        return None, f"{label} must be a whole number."
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        return None, f"{label} must be a whole number."
    if number < 1:
        return None, f"{label} must be at least 1."
    if number > MAX_QTY:
        return None, f"{label} cannot exceed {MAX_QTY:,}."
    return number, None


def _clean_email(value):
    text = "" if value is None else str(value).strip().lower()
    if not text:
        return "", None
    if len(text) > 255 or not _EMAIL_RE.fullmatch(text):
        return None, "Enter a valid customer email address."
    return text, None


def _clean_phone(value):
    text = "" if value is None else str(value).strip()
    if not text:
        return "", None
    if not _PHONE_RE.fullmatch(text):
        return None, "Enter a valid customer phone number."
    return text, None


def _clean_isbn(value):
    text = "" if value is None else str(value).strip()
    if not text:
        return "", None
    cleaned = text.replace("-", "").replace(" ", "").upper()
    if not validators.validate_isbn(cleaned):
        return None, "ISBN must be a valid ISBN-10 or ISBN-13."
    # The current schema accepts numeric ISBNs only; ISBN-10 ending in X cannot be linked as text.
    if "X" in cleaned:
        return None, "This database stores numeric ISBN values only; enter the ISBN-13 version for this title."
    return cleaned, None


def _clean_date(value, label="Needed-by date"):
    text = "" if value is None else str(value).strip()
    if not text:
        return None, None
    try:
        parsed = date.fromisoformat(text)
    except ValueError:
        return None, f"{label} must use YYYY-MM-DD."
    return parsed.isoformat(), None


def _resolve_customer(conn, name, email, phone):
    if email:
        row = conn.execute("SELECT customer_id, customer_name, phone FROM customers WHERE lower(email)=lower(?);", (email,)).fetchone()
        if row:
            if phone and not row["phone"]:
                conn.execute("UPDATE customers SET phone=? WHERE customer_id=?;", (phone, row["customer_id"]))
            return int(row["customer_id"])
    if phone:
        row = conn.execute(
            "SELECT customer_id,email FROM customers WHERE lower(customer_name)=lower(?) AND phone=? ORDER BY customer_id LIMIT 1;",
            (name, phone),
        ).fetchone()
        if row:
            if email and not row["email"]:
                conn.execute("UPDATE customers SET email=? WHERE customer_id=?;", (email, row["customer_id"]))
            return int(row["customer_id"])
    cur = conn.execute("INSERT INTO customers(customer_name,email,phone) VALUES (?,?,?);", (name, email or None, phone or None))
    return int(cur.lastrowid)


def _book_id_for_isbn(conn, isbn):
    if not isbn:
        return None
    row = conn.execute("SELECT book_id FROM books WHERE isbn=?;", (isbn,)).fetchone()
    return int(row["book_id"]) if row else None


def create_special_order(customer_name, email, phone, requested_title, requested_author="",
                         requested_isbn="", quantity=1, needed_by_date="", notes=""):
    user_id, err = _authorize()
    if err:
        return False, err, None

    customer_name, err = _clean_text(customer_name, "Customer name")
    if err: return False, err, None
    email, err = _clean_email(email)
    if err: return False, err, None
    phone, err = _clean_phone(phone)
    if err: return False, err, None
    if not email and not phone:
        return False, "Enter at least one approved customer contact method (email or phone).", None
    requested_title, err = _clean_text(requested_title, "Requested book title")
    if err: return False, err, None
    requested_author, err = _clean_text(requested_author, "Requested author", required=False)
    if err: return False, err, None
    requested_isbn, err = _clean_isbn(requested_isbn)
    if err: return False, err, None
    quantity, err = _positive_int(quantity)
    if err: return False, err, None
    needed_by_date, err = _clean_date(needed_by_date)
    if err: return False, err, None
    notes, err = _clean_text(notes, "Notes", required=False, max_len=MAX_NOTES)
    if err: return False, err, None

    conn = None
    try:
        conn = _connect()
        with conn:
            customer_id = _resolve_customer(conn, customer_name, email, phone)
            cur = conn.execute(
                """INSERT INTO customer_special_orders(customer_id,requested_by,needed_by_date,status,notes)
                   VALUES (?,?,?,'requested',?);""",
                (customer_id, user_id, needed_by_date, notes or None),
            )
            order_id = int(cur.lastrowid)
            book_id = _book_id_for_isbn(conn, requested_isbn)
            conn.execute(
                """INSERT INTO customer_special_order_items(
                       special_order_id,book_id,requested_title,requested_author,requested_isbn,quantity_requested,notes)
                   VALUES (?,?,?,?,?,?,?);""",
                (order_id, book_id, requested_title, requested_author or None,
                 requested_isbn or None, quantity, notes or None),
            )
        logger.info("Special order created id=%s by user_id=%s", order_id, user_id)
        return True, f"Special order #{order_id} was created.", order_id
    except sqlite3.IntegrityError:
        logger.exception("Integrity error creating special order")
        return False, "The special order could not be saved because some information conflicts with existing data.", None
    except sqlite3.Error:
        logger.exception("Database error creating special order")
        return False, "The special order could not be saved. No changes were made.", None
    finally:
        if conn is not None:
            conn.close()


def list_special_orders(search_text="", status="all"):
    _, err = _authorize()
    if err:
        return False, err, []
    search, err = _clean_text(search_text, "Search", required=False)
    if err:
        return False, err, []
    db_status = None
    if status and str(status).lower() != "all":
        status_label = str(status).strip().title()
        if status_label not in DISPLAY_TO_DB:
            return False, "Choose a valid special-order status.", []
        db_status = DISPLAY_TO_DB[status_label]

    conn = None
    try:
        conn = _connect()
        sql = """
            SELECT so.special_order_id, so.request_date, so.needed_by_date, so.status,
                   c.customer_name,
                   soi.requested_title, COALESCE(soi.requested_author,'') AS requested_author,
                   COALESCE(soi.requested_isbn,'') AS requested_isbn,
                   soi.quantity_requested
            FROM customer_special_orders so
            JOIN customers c ON c.customer_id=so.customer_id
            JOIN customer_special_order_items soi ON soi.special_order_id=so.special_order_id
            WHERE 1=1
        """
        params = []
        if db_status:
            sql += " AND so.status=?"
            params.append(db_status)
        if search:
            escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            pattern = f"%{escaped}%"
            sql += """ AND (c.customer_name LIKE ? ESCAPE '\\' COLLATE NOCASE
                              OR soi.requested_title LIKE ? ESCAPE '\\' COLLATE NOCASE
                              OR COALESCE(soi.requested_author,'') LIKE ? ESCAPE '\\' COLLATE NOCASE
                              OR COALESCE(soi.requested_isbn,'') LIKE ? ESCAPE '\\')"""
            params.extend([pattern, pattern, pattern, pattern])
        sql += " ORDER BY so.special_order_id DESC;"
        rows = conn.execute(sql, params).fetchall()
        data = []
        for r in rows:
            item = dict(r)
            item["status_label"] = DB_TO_DISPLAY.get(item["status"], str(item["status"]).replace("_", " ").title())
            data.append(item)
        return True, f"{len(data)} special order(s) found.", data
    except sqlite3.Error:
        logger.exception("Database error listing special orders")
        return False, "Could not load customer special orders right now.", []
    finally:
        if conn is not None:
            conn.close()


def get_special_order(order_id):
    _, err = _authorize()
    if err:
        return False, err, None
    try:
        order_id = int(order_id)
        if order_id < 1: raise ValueError
    except (TypeError, ValueError):
        return False, "Please select a special order first.", None

    conn = None
    try:
        conn = _connect()
        row = conn.execute(
            """SELECT so.*, c.customer_name,c.email,c.phone,u.username,
                      soi.special_order_item_id,soi.book_id,soi.requested_title,
                      COALESCE(soi.requested_author,'') AS requested_author,
                      COALESCE(soi.requested_isbn,'') AS requested_isbn,
                      soi.quantity_requested,soi.quantity_received,soi.quantity_fulfilled
               FROM customer_special_orders so
               JOIN customers c ON c.customer_id=so.customer_id
               LEFT JOIN users u ON u.user_id=so.requested_by
               JOIN customer_special_order_items soi ON soi.special_order_id=so.special_order_id
               WHERE so.special_order_id=?;""",
            (order_id,),
        ).fetchone()
        if not row:
            return False, "The selected special order could not be found.", None
        data = dict(row)
        data["status_label"] = DB_TO_DISPLAY.get(data["status"], data["status"].replace("_", " ").title())
        return True, "Special order loaded.", data
    except sqlite3.Error:
        logger.exception("Database error loading special order id=%s", order_id)
        return False, "Could not load the selected special order.", None
    finally:
        if conn is not None:
            conn.close()


def update_status(order_id, new_status):
    user_id, err = _authorize()
    if err:
        return False, err, None
    try:
        order_id = int(order_id)
        if order_id < 1: raise ValueError
    except (TypeError, ValueError):
        return False, "Please select a special order first.", None
    label = str(new_status or "").strip().title()
    if label not in DISPLAY_TO_DB:
        return False, "Choose a valid special-order status.", None
    target = DISPLAY_TO_DB[label]

    conn = None
    try:
        conn = _connect()
        with conn:
            row = conn.execute("SELECT status FROM customer_special_orders WHERE special_order_id=?;", (order_id,)).fetchone()
            if not row:
                return False, "The selected special order could not be found.", None
            current = row["status"]
            if target == current:
                return False, f"The order is already {label}.", None
            if target not in _ALLOWED_TRANSITIONS.get(current, set()):
                current_label = DB_TO_DISPLAY.get(current, current.replace("_", " ").title())
                return False, f"A {current_label} order cannot move directly to {label}.", None
            if target == "completed":
                conn.execute("UPDATE customer_special_orders SET status=?,completed_at=CURRENT_TIMESTAMP WHERE special_order_id=?;", (target, order_id))
                conn.execute("UPDATE customer_special_order_items SET quantity_received=quantity_requested, quantity_fulfilled=quantity_requested WHERE special_order_id=?;", (order_id,))
            elif target in {"partially_received", "ready_for_pickup"}:
                conn.execute("UPDATE customer_special_orders SET status=? WHERE special_order_id=?;", (target, order_id))
                if target == "partially_received":
                    conn.execute("UPDATE customer_special_order_items SET quantity_received=quantity_requested WHERE special_order_id=?;", (order_id,))
            else:
                conn.execute("UPDATE customer_special_orders SET status=? WHERE special_order_id=?;", (target, order_id))
        logger.info("Special order status changed id=%s %s->%s user_id=%s", order_id, current, target, user_id)
        return True, f"Special order #{order_id} is now {label}.", label
    except sqlite3.Error:
        logger.exception("Database error changing special order status id=%s", order_id)
        return False, "The status could not be changed. No changes were made.", None
    finally:
        if conn is not None:
            conn.close()
