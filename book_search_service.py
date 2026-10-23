"""
Bookstore Management System
Module: book_search_service.py
Sprint: Sprint 1
Task: S1-T06 - Implement title, author, and ISBN search (EP-05)

Read-only catalog search used by Book Search. The module supports both the
original Sprint 1 database structure and Amanda's revised consolidated schema.
Searches are parameterized and results never include supplier costs or user data.
"""

import logging
import re
import sqlite3

import auth_service
import database

logger = logging.getLogger("bookstore.book_search")

MAX_SEARCH_LEN = 255
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")
ALLOWED_FIELDS = {"all", "title", "author", "isbn"}
VIEW_ROLES = {"owner", "staff"}


def _connect():
    return database.get_connection()


def _table_exists(conn, table_name):
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?;", (table_name,)
    ).fetchone()
    return row is not None


def _columns(conn, table_name):
    if not _table_exists(conn, table_name):
        return set()
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table_name});").fetchall()}


def _session_role(conn=None):
    """Get role from the current session or Amanda's normalized role tables."""
    user = auth_service.get_current_user() or {}
    role = user.get("role")
    if role:
        return str(role).lower()
    user_id = user.get("user_id")
    if not user_id:
        return None

    close_conn = False
    try:
        if conn is None:
            conn = _connect()
            close_conn = True
        user_cols = _columns(conn, "users")
        if "role" in user_cols:
            row = conn.execute("SELECT role FROM users WHERE user_id=?;", (user_id,)).fetchone()
            return str(row["role"]).lower() if row and row["role"] else None
        if "role_id" in user_cols and _table_exists(conn, "roles"):
            row = conn.execute(
                "SELECT r.role_name FROM users u JOIN roles r ON r.role_id=u.role_id "
                "WHERE u.user_id=?;",
                (user_id,),
            ).fetchone()
            return str(row["role_name"]).lower() if row and row["role_name"] else None
        return None
    except sqlite3.Error:
        logger.exception("Could not resolve current user's role")
        return None
    finally:
        if close_conn and conn is not None:
            conn.close()


def _authorize(conn=None):
    user = auth_service.get_current_user() or {}
    if not user.get("user_id"):
        return False, "You must be signed in to search the catalog."
    role = _session_role(conn)
    if role not in VIEW_ROLES:
        return False, "You do not have permission to view the catalog."
    return True, ""


def _clean_search(raw, field):
    field = str(field or "all").strip().lower()
    if field not in ALLOWED_FIELDS:
        return None, None, "Choose All, Title, Author, or ISBN for the search field."

    text = "" if raw is None else str(raw).strip()
    if len(text) > MAX_SEARCH_LEN:
        return None, None, f"Search text must be {MAX_SEARCH_LEN} characters or fewer."
    if _CONTROL_CHARS.search(text):
        return None, None, "Search text contains characters that are not allowed."

    if field == "isbn" and text:
        cleaned_isbn = text.replace("-", "").replace(" ", "").upper()
        if not re.fullmatch(r"[0-9X]+", cleaned_isbn):
            return None, None, "ISBN search can contain only digits, X, spaces, or hyphens."
        text = cleaned_isbn

    return text, field, ""


def _escape_like(text):
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _availability_from_old(row):
    if not bool(row["active"]):
        return "Inactive"
    qty = int(row["quantity"] or 0)
    reorder = int(row["reorder_level"] or 0)
    if qty == 0:
        return "Out of stock"
    if qty <= reorder:
        return "Low stock"
    return "In stock"


def _friendly_inventory_status(status, quantity):
    status = (status or "").strip().lower()
    labels = {
        "in_stock": "In stock",
        "low_stock": "Low stock",
        "out_of_stock": "Out of stock",
        "discontinued": "Discontinued",
    }
    if status in labels:
        return labels[status]
    if status:
        return status.replace("_", " ").title()
    return "Not stocked" if int(quantity or 0) == 0 else "In stock"


def _search_old(conn, text, field, include_inactive):
    sql = (
        "SELECT book_id,isbn,title,author,price_cents,quantity,reorder_level,active "
        "FROM books WHERE 1=1"
    )
    params = []
    if not include_inactive:
        sql += " AND active=1"

    if text:
        escaped = _escape_like(text)
        pattern = f"%{escaped}%"
        if field == "title":
            sql += " AND LOWER(title) LIKE LOWER(?) ESCAPE '\\'"
            params.append(pattern)
        elif field == "author":
            sql += " AND LOWER(author) LIKE LOWER(?) ESCAPE '\\'"
            params.append(pattern)
        elif field == "isbn":
            sql += " AND REPLACE(REPLACE(UPPER(isbn),'-',''),' ','') LIKE ? ESCAPE '\\'"
            params.append(pattern.upper())
        else:
            # ISBN gets a second normalized pattern so a search with dashes/spaces still works.
            isbn_text = text.replace("-", "").replace(" ", "").upper()
            isbn_pattern = f"%{_escape_like(isbn_text)}%"
            sql += (
                " AND (LOWER(title) LIKE LOWER(?) ESCAPE '\\' "
                "OR LOWER(author) LIKE LOWER(?) ESCAPE '\\' "
                "OR REPLACE(REPLACE(UPPER(isbn),'-',''),' ','') LIKE ? ESCAPE '\\')"
            )
            params.extend([pattern, pattern, isbn_pattern])

    sql += " ORDER BY title COLLATE NOCASE, author COLLATE NOCASE, isbn;"
    rows = conn.execute(sql, params).fetchall()
    results = []
    for row in rows:
        results.append({
            "book_id": row["book_id"],
            "isbn": row["isbn"],
            "title": row["title"],
            "author": row["author"],
            "price_cents": int(row["price_cents"]),
            "quantity": int(row["quantity"]),
            "availability": _availability_from_old(row),
            "active": bool(row["active"]),
        })
    return results


def _search_revised(conn, text, field, include_inactive):
    # Only customer selling price is selected. Supplier costs are intentionally not queried.
    sql = """
        SELECT
            b.book_id,
            b.isbn,
            b.title,
            COALESCE((
                SELECT GROUP_CONCAT(a.author_name, ', ')
                FROM book_authors ba
                JOIN authors a ON a.author_id=ba.author_id
                WHERE ba.book_id=b.book_id
            ), '') AS author,
            (
                SELECT cp.sale_price
                FROM customer_pricing cp
                WHERE cp.book_id=b.book_id
                  AND date(cp.effective_from) <= date('now')
                  AND (cp.effective_to IS NULL OR date(cp.effective_to) >= date('now'))
                ORDER BY date(cp.effective_from) DESC, cp.customer_price_id DESC
                LIMIT 1
            ) AS sale_price,
            COALESCE(i.quantity_on_hand,0) AS quantity,
            COALESCE(st.status_name,'') AS inventory_status
        FROM books b
        LEFT JOIN inventory i ON i.book_id=b.book_id
        LEFT JOIN inventory_statuses st ON st.inventory_status_id=i.inventory_status_id
        WHERE 1=1
    """
    params = []
    if not include_inactive:
        sql += " AND COALESCE(st.status_name,'') <> 'discontinued'"

    if text:
        escaped = _escape_like(text)
        pattern = f"%{escaped}%"
        author_clause = (
            "EXISTS (SELECT 1 FROM book_authors ba2 JOIN authors a2 ON a2.author_id=ba2.author_id "
            "WHERE ba2.book_id=b.book_id AND LOWER(a2.author_name) LIKE LOWER(?) ESCAPE '\\')"
        )
        if field == "title":
            sql += " AND LOWER(b.title) LIKE LOWER(?) ESCAPE '\\'"
            params.append(pattern)
        elif field == "author":
            sql += " AND " + author_clause
            params.append(pattern)
        elif field == "isbn":
            sql += " AND REPLACE(REPLACE(UPPER(b.isbn),'-',''),' ','') LIKE ? ESCAPE '\\'"
            params.append(pattern.upper())
        else:
            isbn_text = text.replace("-", "").replace(" ", "").upper()
            isbn_pattern = f"%{_escape_like(isbn_text)}%"
            sql += (
                " AND (LOWER(b.title) LIKE LOWER(?) ESCAPE '\\' OR "
                + author_clause
                + " OR REPLACE(REPLACE(UPPER(b.isbn),'-',''),' ','') LIKE ? ESCAPE '\\')"
            )
            params.extend([pattern, pattern, isbn_pattern])

    sql += " ORDER BY b.title COLLATE NOCASE, author COLLATE NOCASE, b.isbn;"
    rows = conn.execute(sql, params).fetchall()
    results = []
    for row in rows:
        cents = None if row["sale_price"] is None else int(round(float(row["sale_price"]) * 100))
        availability = _friendly_inventory_status(row["inventory_status"], row["quantity"])
        results.append({
            "book_id": row["book_id"],
            "isbn": row["isbn"],
            "title": row["title"],
            "author": row["author"] or "Unknown",
            "price_cents": cents,
            "quantity": int(row["quantity"] or 0),
            "availability": availability,
            "active": availability != "Discontinued",
        })
    return results


def search_books(search_text="", search_by="all", include_inactive=False):
    """Search title, author, or ISBN and return read-only catalog information.

    Blank text returns the current catalog. LIKE wildcard characters entered by
    the user are escaped so they are treated as normal characters. All values are
    supplied through query parameters.
    """
    text, field, err = _clean_search(search_text, search_by)
    if err:
        return False, err, []

    conn = None
    try:
        conn = _connect()
        ok, err = _authorize(conn)
        if not ok:
            return False, err, []

        if not _table_exists(conn, "books"):
            return False, "The book catalog is not available yet.", []

        book_cols = _columns(conn, "books")
        if {"author", "price_cents", "quantity", "active"}.issubset(book_cols):
            results = _search_old(conn, text, field, bool(include_inactive))
        elif _table_exists(conn, "book_authors") and _table_exists(conn, "authors"):
            results = _search_revised(conn, text, field, bool(include_inactive))
        else:
            return False, "The current book database structure is not supported by Book Search.", []

        if not results:
            return True, "No books matched your search.", []
        if text:
            noun = "book" if len(results) == 1 else "books"
            return True, f"Found {len(results)} {noun}.", results
        noun = "book" if len(results) == 1 else "books"
        return True, f"Showing {len(results)} {noun} in the catalog.", results

    except sqlite3.Error:
        logger.exception("Database error searching catalog")
        return False, "Could not search the catalog right now.", []
    finally:
        if conn is not None:
            conn.close()
