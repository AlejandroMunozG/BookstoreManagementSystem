"""
Bookstore Management System
Module: inventory_service.py
Author: Joseph Owens (Development Team)
Sprint: Sprint 1 (October 6-19, 2026)
Task: S1-T05 - Implement inventory create, update, and deactivate functions (EP-04)
Description: Business logic for adding, editing, viewing, deactivating,
             reactivating, and adjusting stock for books. Every function:
               - checks that a user is logged in and has permission,
               - validates and normalizes input before touching the database,
               - uses parameterized queries only (no string-built SQL),
               - returns (success: bool, message: str, data) so the GUI can show a
                 safe message without exposing internal errors.
             Quantity changes after a book is created go through adjust_stock(),
             which updates books.quantity and writes an inventory_adjustments row
             in ONE transaction so stock and its audit trail never disagree.
"""

import logging
import re
import sqlite3
from decimal import Decimal, InvalidOperation

import auth_service
import database

logger = logging.getLogger("bookstore.inventory")

# ---------------------------------------------------------------------------
# Business rules (boundaries) - change here if the Product Owner revises them
# ---------------------------------------------------------------------------
MAX_PRICE_CENTS = 10_000_000      # $100,000.00 upper limit (rare books can be pricey)
MAX_QUANTITY = 100_000            # sanity cap for stock on hand / single adjustment
MAX_REORDER_LEVEL = 10_000
MAX_TEXT_LEN = 255                # title / author
MAX_REASON_LEN = 255

# Role permissions. Assumption pending Product Owner confirmation:
# staff can add, edit and adjust stock; only the owner can deactivate/reactivate.
PERMISSIONS = {
    "create": {"owner", "staff"},
    "update": {"owner", "staff"},
    "adjust": {"owner", "staff"},
    "deactivate": {"owner"},
    "view": {"owner", "staff"},
}

_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")


# ---------------------------------------------------------------------------
# Validation helpers (each returns (value, error_message))
# ---------------------------------------------------------------------------
def normalize_isbn(raw):
    """Strip hyphens/spaces, verify length AND checksum. Returns (isbn, error)."""
    if raw is None or not str(raw).strip():
        return None, "ISBN is required."
    cleaned = str(raw).replace("-", "").replace(" ", "").strip().upper()

    if len(cleaned) == 10:
        if not (cleaned[:9].isdigit() and (cleaned[9].isdigit() or cleaned[9] == "X")):
            return None, "ISBN-10 must be 9 digits followed by a digit or X."
        total = sum((10 - i) * int(c) for i, c in enumerate(cleaned[:9]))
        total += 10 if cleaned[9] == "X" else int(cleaned[9])
        if total % 11 != 0:
            return None, "ISBN-10 check digit is not valid. Please re-check the number."
        return cleaned, None

    if len(cleaned) == 13:
        if not cleaned.isdigit():
            return None, "ISBN-13 must contain only digits."
        total = sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(cleaned[:12]))
        if (10 - total % 10) % 10 != int(cleaned[12]):
            return None, "ISBN-13 check digit is not valid. Please re-check the number."
        return cleaned, None

    return None, "ISBN must be 10 or 13 characters (hyphens and spaces are ignored)."


def parse_text(raw, field):
    """Required single-line text: trimmed, non-blank, length-limited, no control characters."""
    if raw is None:
        return None, f"{field} is required."
    text = str(raw).strip()
    if not text:
        return None, f"{field} is required."
    if len(text) > MAX_TEXT_LEN:
        return None, f"{field} must be {MAX_TEXT_LEN} characters or fewer."
    if _CONTROL_CHARS.search(text):
        return None, f"{field} contains characters that are not allowed."
    return text, None


def parse_price(raw):
    """Dollar amount -> integer cents. Accepts '19.99', '$19.99', '1,250.00'. Max 2 decimals."""
    if raw is None or isinstance(raw, bool) or not str(raw).strip():
        return None, "Price is required."
    text = str(raw).strip().replace("$", "").replace(",", "")
    try:
        amount = Decimal(text)
    except InvalidOperation:
        return None, "Price must be a number, for example 19.99."
    if not amount.is_finite():
        return None, "Price must be a number, for example 19.99."
    if amount < 0:
        return None, "Price cannot be negative."
    if amount != amount.quantize(Decimal("0.01")):
        return None, "Price can have at most two decimal places."
    cents = int(amount * 100)
    if cents > MAX_PRICE_CENTS:
        return None, f"Price cannot exceed ${MAX_PRICE_CENTS / 100:,.2f}."
    return cents, None


def parse_whole_number(raw, field, minimum, maximum):
    """Whole number in [minimum, maximum]. Rejects decimals like '3.5' instead of truncating."""
    if raw is None or isinstance(raw, bool):
        return None, f"{field} is required."
    if isinstance(raw, int):
        value = raw
    else:
        text = str(raw).strip()
        if not re.fullmatch(r"[+-]?\d+", text):
            return None, f"{field} must be a whole number."
        value = int(text)
    if value < minimum or value > maximum:
        return None, f"{field} must be between {minimum:,} and {maximum:,}."
    return value, None


def availability(quantity, reorder_level, active):
    """Human-readable availability shown in the inventory screen."""
    if not active:
        return "Inactive"
    if quantity == 0:
        return "Out of stock"
    if quantity <= reorder_level:
        return "Low stock"
    return "In stock"


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------
def _authorize(action):
    """Returns (user_id, error). Requires an active session with a permitted role."""
    user = auth_service.get_current_user()
    if not user or not user.get("user_id"):
        return None, "You must be signed in to do that."
    if user.get("role") not in PERMISSIONS[action]:
        logger.warning("Permission denied: user_id=%s role=%s action=%s",
                       user.get("user_id"), user.get("role"), action)
        return None, "You do not have permission to do that."
    return user["user_id"], None


def _row_to_dict(row):
    book = dict(row)
    book["active"] = bool(book["active"])
    book["availability"] = availability(book["quantity"], book["reorder_level"], book["active"])
    return book


def _connect():
    return database.get_connection()


_GENERIC_ERROR = "Something went wrong saving the book. No changes were made."


# ---------------------------------------------------------------------------
# Public API used by the GUI (and later by sales / supplier-order modules)
# ---------------------------------------------------------------------------
def add_book(isbn, title, author, price, quantity=0, reorder_level=0):
    """Create a book. Initial stock (if > 0) is logged as an inventory adjustment."""
    user_id, err = _authorize("create")
    if err:
        return False, err, None

    isbn, err = normalize_isbn(isbn)
    if err:
        return False, err, None
    title, err = parse_text(title, "Title")
    if err:
        return False, err, None
    author, err = parse_text(author, "Author")
    if err:
        return False, err, None
    price_cents, err = parse_price(price)
    if err:
        return False, err, None
    quantity, err = parse_whole_number(quantity, "Quantity", 0, MAX_QUANTITY)
    if err:
        return False, err, None
    reorder_level, err = parse_whole_number(reorder_level, "Reorder level", 0, MAX_REORDER_LEVEL)
    if err:
        return False, err, None

    conn = None
    try:
        conn = _connect()
        with conn:  # one transaction: commit on success, roll back on any error
            if conn.execute("SELECT 1 FROM books WHERE isbn = ?;", (isbn,)).fetchone():
                return False, f"A book with ISBN {isbn} already exists.", None
            cur = conn.execute(
                "INSERT INTO books (isbn, title, author, price_cents, quantity, reorder_level, active) "
                "VALUES (?, ?, ?, ?, ?, ?, 1);",
                (isbn, title, author, price_cents, quantity, reorder_level),
            )
            book_id = cur.lastrowid
            if quantity > 0:
                conn.execute(
                    "INSERT INTO inventory_adjustments (book_id, adjusted_by, change_qty, reason) "
                    "VALUES (?, ?, ?, ?);",
                    (book_id, user_id, quantity, "Initial stock"),
                )
        logger.info("Book added: book_id=%s isbn=%s by user_id=%s", book_id, isbn, user_id)
        return True, f'"{title}" was added to inventory.', book_id
    except sqlite3.IntegrityError:
        # e.g. a duplicate ISBN inserted at the same moment by another workstation
        logger.exception("Integrity error adding book isbn=%s", isbn)
        return False, f"A book with ISBN {isbn} already exists.", None
    except sqlite3.Error:
        logger.exception("Database error adding book")
        return False, _GENERIC_ERROR, None
    finally:
        if conn is not None:
            conn.close()


def update_book(book_id, isbn, title, author, price, reorder_level):
    """Edit book details. Quantity is NOT edited here - use adjust_stock() so changes are audited."""
    user_id, err = _authorize("update")
    if err:
        return False, err, None
    book_id, err = parse_whole_number(book_id, "Book", 1, 2**62)
    if err:
        return False, "Please select a book first.", None

    isbn, err = normalize_isbn(isbn)
    if err:
        return False, err, None
    title, err = parse_text(title, "Title")
    if err:
        return False, err, None
    author, err = parse_text(author, "Author")
    if err:
        return False, err, None
    price_cents, err = parse_price(price)
    if err:
        return False, err, None
    reorder_level, err = parse_whole_number(reorder_level, "Reorder level", 0, MAX_REORDER_LEVEL)
    if err:
        return False, err, None

    conn = None
    try:
        conn = _connect()
        with conn:
            if not conn.execute("SELECT 1 FROM books WHERE book_id = ?;", (book_id,)).fetchone():
                return False, "That book no longer exists.", None
            if conn.execute("SELECT 1 FROM books WHERE isbn = ? AND book_id <> ?;",
                            (isbn, book_id)).fetchone():
                return False, f"Another book already uses ISBN {isbn}.", None
            conn.execute(
                "UPDATE books SET isbn = ?, title = ?, author = ?, price_cents = ?, reorder_level = ? "
                "WHERE book_id = ?;",
                (isbn, title, author, price_cents, reorder_level, book_id),
            )
        logger.info("Book updated: book_id=%s by user_id=%s", book_id, user_id)
        return True, f'"{title}" was updated.', book_id
    except sqlite3.IntegrityError:
        logger.exception("Integrity error updating book_id=%s", book_id)
        return False, f"Another book already uses ISBN {isbn}.", None
    except sqlite3.Error:
        logger.exception("Database error updating book_id=%s", book_id)
        return False, _GENERIC_ERROR, None
    finally:
        if conn is not None:
            conn.close()


def set_book_active(book_id, active):
    """Deactivate (active=False) or reactivate (active=True). Books are never hard-deleted,
    so sales and order history that reference them stay intact."""
    user_id, err = _authorize("deactivate")
    if err:
        return False, err, None
    book_id, err = parse_whole_number(book_id, "Book", 1, 2**62)
    if err:
        return False, "Please select a book first.", None

    conn = None
    try:
        conn = _connect()
        with conn:
            row = conn.execute("SELECT title, active FROM books WHERE book_id = ?;", (book_id,)).fetchone()
            if not row:
                return False, "That book no longer exists.", None
            if bool(row["active"]) == bool(active):
                state = "active" if active else "inactive"
                return False, f'"{row["title"]}" is already {state}.', None
            conn.execute("UPDATE books SET active = ? WHERE book_id = ?;", (1 if active else 0, book_id))
        verb = "reactivated" if active else "deactivated"
        logger.info("Book %s: book_id=%s by user_id=%s", verb, book_id, user_id)
        return True, f'"{row["title"]}" was {verb}.', book_id
    except sqlite3.Error:
        logger.exception("Database error changing active flag for book_id=%s", book_id)
        return False, _GENERIC_ERROR, None
    finally:
        if conn is not None:
            conn.close()


def deactivate_book(book_id):
    return set_book_active(book_id, False)


def reactivate_book(book_id):
    return set_book_active(book_id, True)


def adjust_stock(book_id, change_qty, reason):
    """Add or remove stock (e.g. +5 'Found in back room', -1 'Damaged').
    Updates quantity and writes the audit row atomically; rejects changes that
    would take stock below zero."""
    user_id, err = _authorize("adjust")
    if err:
        return False, err, None
    book_id, err = parse_whole_number(book_id, "Book", 1, 2**62)
    if err:
        return False, "Please select a book first.", None
    change_qty, err = parse_whole_number(change_qty, "Adjustment", -MAX_QUANTITY, MAX_QUANTITY)
    if err:
        return False, err, None
    if change_qty == 0:
        return False, "Adjustment cannot be zero.", None
    reason, err = parse_text(reason, "Reason")
    if err:
        return False, err, None
    if len(reason) > MAX_REASON_LEN:
        return False, f"Reason must be {MAX_REASON_LEN} characters or fewer.", None

    conn = None
    try:
        conn = _connect()
        with conn:
            row = conn.execute("SELECT title, quantity, active FROM books WHERE book_id = ?;",
                               (book_id,)).fetchone()
            if not row:
                return False, "That book no longer exists.", None
            if not row["active"]:
                return False, "Reactivate this book before adjusting its stock.", None
            new_qty = row["quantity"] + change_qty
            if new_qty < 0:
                return False, (f"Only {row['quantity']} in stock; cannot remove {-change_qty}."), None
            if new_qty > MAX_QUANTITY:
                return False, f"Stock cannot exceed {MAX_QUANTITY:,}.", None
            # Guarded update: the WHERE clause re-checks stock so a concurrent sale
            # cannot push the quantity negative between the SELECT and the UPDATE.
            cur = conn.execute(
                "UPDATE books SET quantity = quantity + ? WHERE book_id = ? AND quantity + ? >= 0;",
                (change_qty, book_id, change_qty),
            )
            if cur.rowcount != 1:
                raise sqlite3.IntegrityError("stock changed during adjustment")
            conn.execute(
                "INSERT INTO inventory_adjustments (book_id, adjusted_by, change_qty, reason) "
                "VALUES (?, ?, ?, ?);",
                (book_id, user_id, change_qty, reason),
            )
        logger.info("Stock adjusted: book_id=%s change=%s by user_id=%s", book_id, change_qty, user_id)
        return True, f'Stock for "{row["title"]}" is now {new_qty}.', new_qty
    except sqlite3.Error:
        logger.exception("Database error adjusting stock for book_id=%s", book_id)
        return False, "Stock could not be adjusted. No changes were made.", None
    finally:
        if conn is not None:
            conn.close()


def get_book(book_id):
    _, err = _authorize("view")
    if err:
        return False, err, None
    book_id, err = parse_whole_number(book_id, "Book", 1, 2**62)
    if err:
        return False, "Please select a book first.", None
    conn = None
    try:
        conn = _connect()
        row = conn.execute(
            "SELECT book_id, isbn, title, author, price_cents, quantity, reorder_level, active "
            "FROM books WHERE book_id = ?;", (book_id,)).fetchone()
        if not row:
            return False, "That book no longer exists.", None
        return True, "", _row_to_dict(row)
    except sqlite3.Error:
        logger.exception("Database error reading book_id=%s", book_id)
        return False, "Could not load the book.", None
    finally:
        if conn is not None:
            conn.close()


def list_books(filter_text="", include_inactive=False):
    """Inventory list for the screen. filter_text does a simple partial match on
    title, author or ISBN (full search is S1-T06). LIKE wildcards in user input
    are escaped so '%' and '_' are matched literally."""
    _, err = _authorize("view")
    if err:
        return False, err, []
    text = (filter_text or "").strip()[:MAX_TEXT_LEN]
    sql = ("SELECT book_id, isbn, title, author, price_cents, quantity, reorder_level, active "
           "FROM books WHERE 1=1")
    params = []
    if not include_inactive:
        sql += " AND active = 1"
    if text:
        escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
        sql += (" AND (title LIKE ? ESCAPE '\\' OR author LIKE ? ESCAPE '\\'"
                " OR isbn LIKE ? ESCAPE '\\')")
        params += [pattern, pattern, pattern.replace("-", "")]
    sql += " ORDER BY title COLLATE NOCASE, author COLLATE NOCASE;"
    conn = None
    try:
        conn = _connect()
        rows = conn.execute(sql, params).fetchall()
        return True, "", [_row_to_dict(r) for r in rows]
    except sqlite3.Error:
        logger.exception("Database error listing books")
        return False, "Could not load inventory.", []
    finally:
        if conn is not None:
            conn.close()


def get_adjustment_history(book_id, limit=50):
    """Most recent stock adjustments for one book (who, when, change, reason)."""
    _, err = _authorize("view")
    if err:
        return False, err, []
    book_id, err = parse_whole_number(book_id, "Book", 1, 2**62)
    if err:
        return False, "Please select a book first.", []
    conn = None
    try:
        conn = _connect()
        rows = conn.execute(
            "SELECT a.adjusted_at, u.username, a.change_qty, a.reason "
            "FROM inventory_adjustments a JOIN users u ON u.user_id = a.adjusted_by "
            "WHERE a.book_id = ? ORDER BY a.adjustment_id DESC LIMIT ?;",
            (book_id, int(limit))).fetchall()
        return True, "", [dict(r) for r in rows]
    except sqlite3.Error:
        logger.exception("Database error reading history for book_id=%s", book_id)
        return False, "Could not load stock history.", []
    finally:
        if conn is not None:
            conn.close()
