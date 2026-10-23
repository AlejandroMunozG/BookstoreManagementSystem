"""
Bookstore Management System
Module: inventory_service.py
Author: Joseph Owens (Development Team)
Sprint: Sprint 1 (October 6-19, 2026)
Task: S1-T05 - Implement inventory create, update, and deactivate functions (EP-04)
Description: Business logic for adding, editing, viewing, deactivating,
             reactivating, and adjusting stock for books, built on the
             23-table schema (books, authors/book_authors, customer_pricing,
             inventory, inventory_statuses, plus inventory_adjustments).

             Every function:
               - checks that a user is signed in and has permission,
               - validates and normalizes input before touching the database,
               - uses parameterized queries only (no string-built SQL),
               - returns (success: bool, message: str, data) so the GUI can show a
                 safe message without exposing internal errors.

             Schema mapping:
               - A "book" in the inventory screen = books row + its authors +
                 its inventory row + its current customer_pricing row.
               - ISBNs are stored as ISBN-13 (the schema allows digits only, so an
                 ISBN-10 ending in X is converted to its ISBN-13 form).
               - Price changes keep history: the old customer_pricing row is closed
                 (effective_to = yesterday) and a new row starts today. A second
                 change on the same day updates today's row.
               - Deactivate = inventory status 'discontinued'. Otherwise the status
                 is kept in sync with quantity: in_stock / low_stock / out_of_stock.
               - Every stock change writes an inventory_adjustments row in the SAME
                 transaction as the quantity change, so stock and its audit trail
                 never disagree.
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
MAX_TEXT_LEN = 255                # title / each author name
MAX_REASON_LEN = 255
MAX_AUTHORS = 10
AUTHOR_SEPARATOR = ";"            # "Gamma; Helm; Johnson" = three authors

# Role permissions. Assumption pending Product Owner confirmation:
# staff can add, edit and adjust stock; only the owner can deactivate/reactivate.
PERMISSIONS = {
    "create": {"owner", "staff"},
    "update": {"owner", "staff"},
    "adjust": {"owner", "staff"},
    "deactivate": {"owner"},
    "view": {"owner", "staff"},
}

STATUS_IN_STOCK = "in_stock"
STATUS_LOW = "low_stock"
STATUS_OUT = "out_of_stock"
STATUS_DISCONTINUED = "discontinued"

_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")


# ---------------------------------------------------------------------------
# Validation helpers (each returns (value, error_message))
# ---------------------------------------------------------------------------
def _isbn10_to_13(isbn10):
    core = "978" + isbn10[:9]
    total = sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(core))
    return core + str((10 - total % 10) % 10)


def _isbn13_to_10(isbn13):
    """ISBN-10 form of a 978-prefixed ISBN-13, or None (979 ISBNs have no ISBN-10)."""
    if not isbn13.startswith("978"):
        return None
    core = isbn13[3:12]
    total = sum((10 - i) * int(c) for i, c in enumerate(core))
    check = (11 - total % 11) % 11
    return core + ("X" if check == 10 else str(check))


def normalize_isbn(raw):
    """Strip hyphens/spaces, verify length AND checksum, return the ISBN-13 form.
    Returns (isbn13, error)."""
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
        return _isbn10_to_13(cleaned), None

    if len(cleaned) == 13:
        if not cleaned.isdigit():
            return None, "ISBN-13 must contain only digits."
        total = sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(cleaned[:12]))
        if (10 - total % 10) % 10 != int(cleaned[12]):
            return None, "ISBN-13 check digit is not valid. Please re-check the number."
        return cleaned, None

    return None, "ISBN must be 10 or 13 characters (hyphens and spaces are ignored)."


def parse_text(raw, field, max_len=MAX_TEXT_LEN):
    """Required single-line text: trimmed, non-blank, length-limited, no control characters."""
    if raw is None:
        return None, f"{field} is required."
    text = str(raw).strip()
    if not text:
        return None, f"{field} is required."
    if len(text) > max_len:
        return None, f"{field} must be {max_len} characters or fewer."
    if _CONTROL_CHARS.search(text):
        return None, f"{field} contains characters that are not allowed."
    return text, None


def parse_authors(raw):
    """One or more author names separated by ';'. Returns (list_of_names, error)."""
    if raw is None or not str(raw).strip():
        return None, "Author is required."
    names, seen = [], set()
    for part in str(raw).split(AUTHOR_SEPARATOR):
        if not part.strip():
            continue
        name, err = parse_text(part, "Each author name")
        if err:
            return None, err
        if name.lower() not in seen:
            seen.add(name.lower())
            names.append(name)
    if not names:
        return None, "Author is required."
    if len(names) > MAX_AUTHORS:
        return None, f"A book can have at most {MAX_AUTHORS} authors."
    return names, None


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


def _status_name(quantity, reorder_level, active):
    if not active:
        return STATUS_DISCONTINUED
    if quantity == 0:
        return STATUS_OUT
    if quantity <= reorder_level:
        return STATUS_LOW
    return STATUS_IN_STOCK


def _cents(sale_price):
    if sale_price is None:
        return None
    return int((Decimal(str(sale_price)) * 100).quantize(Decimal("1")))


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


def _connect():
    return database.get_connection()


def _status_id(conn, name):
    row = conn.execute("SELECT inventory_status_id FROM inventory_statuses WHERE status_name = ?;",
                       (name,)).fetchone()
    if row:
        return row[0]
    return conn.execute("INSERT INTO inventory_statuses (status_name) VALUES (?);", (name,)).lastrowid


def _isbn_taken(conn, isbn13, exclude_book_id=None):
    """True if another book already has this ISBN (in its 13- or 10-digit form)."""
    forms = [isbn13]
    isbn10 = _isbn13_to_10(isbn13)
    if isbn10 and isbn10.isdigit():   # the schema stores digits only
        forms.append(isbn10)
    sql = f"SELECT 1 FROM books WHERE isbn IN ({','.join('?' * len(forms))})"
    params = list(forms)
    if exclude_book_id is not None:
        sql += " AND book_id <> ?"
        params.append(exclude_book_id)
    return conn.execute(sql + ";", params).fetchone() is not None


def _set_authors(conn, book_id, names):
    """Link the book to these authors, reusing existing author rows by name."""
    conn.execute("DELETE FROM book_authors WHERE book_id = ?;", (book_id,))
    for name in names:
        row = conn.execute(
            "SELECT author_id FROM authors WHERE author_name = ? COLLATE NOCASE "
            "ORDER BY author_id LIMIT 1;", (name,)).fetchone()
        author_id = row[0] if row else conn.execute(
            "INSERT INTO authors (author_name) VALUES (?);", (name,)).lastrowid
        conn.execute("INSERT OR IGNORE INTO book_authors (book_id, author_id) VALUES (?, ?);",
                     (book_id, author_id))


def _set_price(conn, book_id, current_price_id, cents):
    """Point the book at a customer_pricing row for this price, keeping history.
    Returns the customer_price_id to store on the inventory row."""
    if current_price_id is not None:
        cur = conn.execute(
            "SELECT sale_price, effective_from, date('now') AS today FROM customer_pricing "
            "WHERE customer_price_id = ?;", (current_price_id,)).fetchone()
        if cur is not None:
            if _cents(cur["sale_price"]) == cents:
                return current_price_id
            if cur["effective_from"] >= cur["today"]:
                # already changed today: correct today's row instead of adding another
                conn.execute("UPDATE customer_pricing SET sale_price = ? WHERE customer_price_id = ?;",
                             (cents / 100, current_price_id))
                return current_price_id
            conn.execute("UPDATE customer_pricing SET effective_to = date('now', '-1 day') "
                         "WHERE customer_price_id = ?;", (current_price_id,))
    return conn.execute(
        "INSERT INTO customer_pricing (book_id, sale_price, effective_from) VALUES (?, ?, date('now'));",
        (book_id, cents / 100)).lastrowid


def _ensure_inventory_row(conn, book_id):
    """Books created by other modules may not have an inventory row yet."""
    row = conn.execute("SELECT * FROM inventory WHERE book_id = ?;", (book_id,)).fetchone()
    if row:
        return row
    conn.execute("INSERT INTO inventory (book_id, inventory_status_id, quantity_on_hand, reorder_level) "
                 "VALUES (?, ?, 0, 0);", (book_id, _status_id(conn, STATUS_OUT)))
    return conn.execute("SELECT * FROM inventory WHERE book_id = ?;", (book_id,)).fetchone()


_BOOK_SELECT = """
SELECT b.book_id, b.isbn, b.title,
       COALESCE((SELECT group_concat(author_name, '; ') FROM (
                    SELECT a.author_name FROM book_authors ba
                    JOIN authors a ON a.author_id = ba.author_id
                    WHERE ba.book_id = b.book_id ORDER BY a.author_id)), '') AS author,
       cp.sale_price,
       COALESCE(i.quantity_on_hand, 0) AS quantity,
       COALESCE(i.reorder_level, 0) AS reorder_level,
       COALESCE(s.status_name, 'out_of_stock') AS status_name
FROM books b
LEFT JOIN inventory i ON i.book_id = b.book_id
LEFT JOIN inventory_statuses s ON s.inventory_status_id = i.inventory_status_id
LEFT JOIN customer_pricing cp ON cp.customer_price_id = i.customer_price_id
"""


def _row_to_dict(row):
    active = row["status_name"] != STATUS_DISCONTINUED
    cents = _cents(row["sale_price"])
    return {
        "book_id": row["book_id"],
        "isbn": row["isbn"],
        "title": row["title"],
        "author": row["author"],
        "price_cents": cents if cents is not None else 0,
        "quantity": row["quantity"],
        "reorder_level": row["reorder_level"],
        "active": active,
        "availability": availability(row["quantity"], row["reorder_level"], active),
    }


_GENERIC_ERROR = "Something went wrong saving the book. No changes were made."


# ---------------------------------------------------------------------------
# Public API used by the GUI (and later by sales / supplier-order modules)
# ---------------------------------------------------------------------------
def add_book(isbn, title, author, price, quantity=0, reorder_level=0):
    """Create a book with its authors, price and inventory row. Initial stock
    (if > 0) is logged as an inventory adjustment."""
    user_id, err = _authorize("create")
    if err:
        return False, err, None

    isbn, err = normalize_isbn(isbn)
    if err:
        return False, err, None
    title, err = parse_text(title, "Title")
    if err:
        return False, err, None
    authors, err = parse_authors(author)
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
            if _isbn_taken(conn, isbn):
                return False, f"A book with ISBN {isbn} already exists.", None
            book_id = conn.execute("INSERT INTO books (isbn, title) VALUES (?, ?);",
                                   (isbn, title)).lastrowid
            _set_authors(conn, book_id, authors)
            price_id = _set_price(conn, book_id, None, price_cents)
            conn.execute(
                "INSERT INTO inventory (book_id, customer_price_id, inventory_status_id, "
                "quantity_on_hand, reorder_level) VALUES (?, ?, ?, ?, ?);",
                (book_id, price_id, _status_id(conn, _status_name(quantity, reorder_level, True)),
                 quantity, reorder_level))
            if quantity > 0:
                conn.execute(
                    "INSERT INTO inventory_adjustments (book_id, adjusted_by, change_qty, reason) "
                    "VALUES (?, ?, ?, ?);", (book_id, user_id, quantity, "Initial stock"))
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
    """Edit ISBN, title, authors, price and reorder level. Quantity is NOT edited
    here - use adjust_stock() so every change is audited."""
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
    authors, err = parse_authors(author)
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
            if _isbn_taken(conn, isbn, exclude_book_id=book_id):
                return False, f"Another book already uses ISBN {isbn}.", None
            conn.execute("UPDATE books SET isbn = ?, title = ? WHERE book_id = ?;",
                         (isbn, title, book_id))
            _set_authors(conn, book_id, authors)
            inv = _ensure_inventory_row(conn, book_id)
            price_id = _set_price(conn, book_id, inv["customer_price_id"], price_cents)
            active = _status_of(conn, inv) != STATUS_DISCONTINUED
            conn.execute(
                "UPDATE inventory SET customer_price_id = ?, reorder_level = ?, inventory_status_id = ?, "
                "last_updated = CURRENT_TIMESTAMP WHERE book_id = ?;",
                (price_id, reorder_level,
                 _status_id(conn, _status_name(inv["quantity_on_hand"], reorder_level, active)), book_id))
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


def _status_of(conn, inv_row):
    row = conn.execute("SELECT status_name FROM inventory_statuses WHERE inventory_status_id = ?;",
                       (inv_row["inventory_status_id"],)).fetchone()
    return row[0] if row else STATUS_OUT


def set_book_active(book_id, active):
    """Deactivate (status 'discontinued') or reactivate. Books are never deleted,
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
            book = conn.execute("SELECT title FROM books WHERE book_id = ?;", (book_id,)).fetchone()
            if not book:
                return False, "That book no longer exists.", None
            inv = _ensure_inventory_row(conn, book_id)
            is_active = _status_of(conn, inv) != STATUS_DISCONTINUED
            if is_active == bool(active):
                state = "active" if active else "inactive"
                return False, f'"{book["title"]}" is already {state}.', None
            new_status = _status_name(inv["quantity_on_hand"], inv["reorder_level"], bool(active))
            conn.execute("UPDATE inventory SET inventory_status_id = ?, last_updated = CURRENT_TIMESTAMP "
                         "WHERE book_id = ?;", (_status_id(conn, new_status), book_id))
        verb = "reactivated" if active else "deactivated"
        logger.info("Book %s: book_id=%s by user_id=%s", verb, book_id, user_id)
        return True, f'"{book["title"]}" was {verb}.', book_id
    except sqlite3.Error:
        logger.exception("Database error changing active state for book_id=%s", book_id)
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
    Updates quantity and status and writes the audit row atomically; rejects
    changes that would take stock below zero."""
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
    reason, err = parse_text(reason, "Reason", MAX_REASON_LEN)
    if err:
        return False, err, None

    conn = None
    try:
        conn = _connect()
        with conn:
            book = conn.execute("SELECT title FROM books WHERE book_id = ?;", (book_id,)).fetchone()
            if not book:
                return False, "That book no longer exists.", None
            inv = _ensure_inventory_row(conn, book_id)
            if _status_of(conn, inv) == STATUS_DISCONTINUED:
                return False, "Reactivate this book before adjusting its stock.", None
            new_qty = inv["quantity_on_hand"] + change_qty
            if new_qty < 0:
                return False, f"Only {inv['quantity_on_hand']} in stock; cannot remove {-change_qty}.", None
            if new_qty > MAX_QUANTITY:
                return False, f"Stock cannot exceed {MAX_QUANTITY:,}.", None
            # Guarded update: the WHERE clause re-checks stock so a concurrent sale
            # cannot push the quantity negative between the SELECT and the UPDATE.
            cur = conn.execute(
                "UPDATE inventory SET quantity_on_hand = quantity_on_hand + ?, inventory_status_id = ?, "
                "last_updated = CURRENT_TIMESTAMP WHERE book_id = ? AND quantity_on_hand = ?;",
                (change_qty, _status_id(conn, _status_name(new_qty, inv["reorder_level"], True)),
                 book_id, inv["quantity_on_hand"]))
            if cur.rowcount != 1:
                raise sqlite3.IntegrityError("stock changed during adjustment")
            conn.execute(
                "INSERT INTO inventory_adjustments (book_id, adjusted_by, change_qty, reason) "
                "VALUES (?, ?, ?, ?);", (book_id, user_id, change_qty, reason))
        logger.info("Stock adjusted: book_id=%s change=%s by user_id=%s", book_id, change_qty, user_id)
        return True, f'Stock for "{book["title"]}" is now {new_qty}.', new_qty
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
        row = conn.execute(_BOOK_SELECT + " WHERE b.book_id = ?;", (book_id,)).fetchone()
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
    sql = _BOOK_SELECT + " WHERE 1=1"
    params = []
    if not include_inactive:
        sql += " AND COALESCE(s.status_name, '') <> ?"
        params.append(STATUS_DISCONTINUED)
    if text:
        escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
        sql += (" AND (b.title LIKE ? ESCAPE '\\' OR b.isbn LIKE ? ESCAPE '\\' OR EXISTS ("
                "SELECT 1 FROM book_authors ba JOIN authors a ON a.author_id = ba.author_id "
                "WHERE ba.book_id = b.book_id AND a.author_name LIKE ? ESCAPE '\\'))")
        params += [pattern, pattern.replace("-", ""), pattern]
    sql += " ORDER BY b.title COLLATE NOCASE, b.book_id;"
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


def get_price_history(book_id):
    """All customer prices for one book, newest first (effective_from, effective_to, price_cents)."""
    _, err = _authorize("view")
    if err:
        return False, err, []
    conn = None
    try:
        conn = _connect()
        rows = conn.execute(
            "SELECT effective_from, effective_to, sale_price FROM customer_pricing "
            "WHERE book_id = ? ORDER BY effective_from DESC, customer_price_id DESC;", (book_id,)).fetchall()
        return True, "", [{"effective_from": r["effective_from"], "effective_to": r["effective_to"],
                           "price_cents": _cents(r["sale_price"])} for r in rows]
    except sqlite3.Error:
        logger.exception("Database error reading price history for book_id=%s", book_id)
        return False, "Could not load price history.", []
    finally:
        if conn is not None:
            conn.close()
