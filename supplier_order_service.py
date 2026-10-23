"""
Bookstore Management System
Module: supplier_order_service.py
Author: Adam Toucheque (Development Team)
Sprint: Sprint 1 (October 6-19, 2026)
Task: S1-T09 - Implement supplier order creation and tracking (EP-08)

Purpose:
    Business logic for supplier purchase orders, status tracking, receiving,
    and inventory updates. The module is intentionally compatible with both
    the original Sprint 1 schema currently used by the shared application and
    Amanda's revised consolidated schema.

Authorization decision for Sprint 1:
    * owner: view and manage supplier orders
    * staff: view supplier orders only

Integration notes:
    * S1-T08 supplier management is used as the supplier source.
    * Inventory receiving updates the existing inventory structure atomically.
    * A small book lookup is included only to support S1-T09; it is not the
      full S1-T06 search feature.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import logging
import re
import sqlite3
from typing import Iterable, Mapping, Optional

import auth_service
import database

logger = logging.getLogger("bookstore.supplier_orders")

PERMISSIONS = {
    "view": {"owner", "staff"},
    "manage": {"owner"},
}

MAX_QTY = 1_000_000
MAX_COST_DOLLARS = Decimal("1000000.00")
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")

_GENERIC_READ_ERROR = "Something went wrong loading supplier order information."
_GENERIC_SAVE_ERROR = "Something went wrong saving the supplier order. No changes were made."
_GENERIC_RECEIVE_ERROR = "The shipment could not be received. No inventory changes were made."


def _connect():
    return database.get_connection()


def _table_exists(conn, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?;", (table_name,)
    ).fetchone()
    return row is not None


def _columns(conn, table_name: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table_name});").fetchall()}


def _get_session_role(conn=None) -> Optional[str]:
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
                "WHERE u.user_id=?;", (user_id,)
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
        logger.warning("Permission denied: user_id=%s role=%s action=%s", user_id, role, action)
        return None, role, "You do not have permission to do that."
    return int(user_id), role, None


def _positive_int(value, field="Quantity"):
    try:
        if isinstance(value, bool):
            raise ValueError
        number = int(str(value).strip())
    except (TypeError, ValueError):
        return None, f"{field} must be a whole number."
    if number < 1:
        return None, f"{field} must be at least 1."
    if number > MAX_QTY:
        return None, f"{field} cannot exceed {MAX_QTY:,}."
    return number, None


def _nonnegative_money_to_cents(value):
    try:
        text = str(value).strip().replace("$", "").replace(",", "")
        if not text:
            raise InvalidOperation
        amount = Decimal(text)
        if not amount.is_finite():
            raise InvalidOperation
        amount = amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError, TypeError):
        return None, "Unit cost must be a valid dollar amount."
    if amount < 0:
        return None, "Unit cost cannot be negative."
    if amount > MAX_COST_DOLLARS:
        return None, f"Unit cost cannot exceed ${MAX_COST_DOLLARS:,.2f}."
    return int(amount * 100), None


def _normalize_expected_date(value):
    text = str(value or "").strip()
    if not text:
        return None, "Expected date is required. Use YYYY-MM-DD."
    try:
        parsed = date.fromisoformat(text)
    except ValueError:
        return None, "Expected date must use YYYY-MM-DD."
    if parsed < date.today():
        return None, "Expected date cannot be before today's order date."
    return parsed.isoformat(), None


def _parse_id(value, field):
    try:
        number = int(value)
        if number < 1:
            raise ValueError
        return number, None
    except (TypeError, ValueError):
        return None, f"Please select a {field} first."


def _supplier_orders_table_sql(conn):
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='supplier_orders';"
    ).fetchone()
    return str(row[0] or "") if row else ""


def _schema_supports_shipped(conn) -> bool:
    """Return True when the connected supplier_orders table accepts Shipped."""
    return "'shipped'" in _supplier_orders_table_sql(conn).lower()


def _order_schema(conn):
    cols = _columns(conn, "supplier_orders")
    item_cols = _columns(conn, "supplier_order_items")
    revised = "order_date" in cols
    return {
        "revised": revised,
        "order_date": "order_date" if "order_date" in cols else "ordered_at",
        "expected_date": "expected_date" if "expected_date" in cols else None,
        "received_date": "received_date" if "received_date" in cols else None,
        "qty_ordered": "quantity_ordered" if "quantity_ordered" in item_cols else "ordered_quantity",
        "qty_received": "quantity_received" if "quantity_received" in item_cols else "received_quantity",
        "cost": "unit_cost" if "unit_cost" in item_cols else "unit_cost_cents",
        "initial_status": "pending" if revised else "draft",
        "ordered_status": "ordered" if revised else "submitted",
        "supports_shipped": _schema_supports_shipped(conn),
    }


def _upgrade_original_supplier_orders_for_shipped(conn):
    """
    Safely extend the original Sprint 1 supplier_orders CHECK constraint to
    include ``shipped`` while preserving existing rows and foreign-key links.

    Amanda's revised schema already supports shipped, so this migration only
    runs against the original shared schema used by the local Sprint 1 build.
    """
    cols = _columns(conn, "supplier_orders")
    if "order_date" in cols or _schema_supports_shipped(conn):
        return False

    required = {"supplier_order_id", "supplier_id", "ordered_by", "ordered_at", "status"}
    if not required.issubset(cols):
        return False

    conn.commit()
    fk_state = int(conn.execute("PRAGMA foreign_keys;").fetchone()[0])
    if fk_state:
        conn.execute("PRAGMA foreign_keys=OFF;")
    try:
        conn.execute("DROP TABLE IF EXISTS supplier_orders_compat_new;")
        conn.execute(
            """CREATE TABLE supplier_orders_compat_new (
                supplier_order_id INTEGER PRIMARY KEY,
                supplier_id INTEGER NOT NULL REFERENCES suppliers(supplier_id),
                ordered_by INTEGER NOT NULL REFERENCES users(user_id),
                ordered_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                status TEXT NOT NULL DEFAULT 'draft'
                    CHECK(status IN ('draft','submitted','shipped','partially_received','received','cancelled')),
                expected_date TEXT,
                received_date TEXT
            );"""
        )
        expected_expr = "expected_date" if "expected_date" in cols else "NULL"
        received_expr = "received_date" if "received_date" in cols else "NULL"
        conn.execute(
            f"""INSERT INTO supplier_orders_compat_new(
                    supplier_order_id,supplier_id,ordered_by,ordered_at,status,expected_date,received_date
                )
                SELECT supplier_order_id,supplier_id,ordered_by,ordered_at,status,{expected_expr},{received_expr}
                FROM supplier_orders;"""
        )
        conn.execute("DROP TABLE supplier_orders;")
        conn.execute("ALTER TABLE supplier_orders_compat_new RENAME TO supplier_orders;")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        if fk_state:
            conn.execute("PRAGMA foreign_keys=ON;")

    violations = conn.execute("PRAGMA foreign_key_check;").fetchall()
    if violations:
        raise sqlite3.IntegrityError("Supplier order compatibility migration created a foreign-key violation.")
    return True


def ensure_order_compatibility(conn=None):
    """
    Make the original Sprint 1 database usable with the completed S1-T09 flow.

    The original shared schema is upgraded in place to preserve its existing
    draft/submitted terminology while adding expected/received dates and the
    Shipped state. Amanda's revised schema already contains these capabilities
    and is left unchanged.
    """
    own_conn = None
    try:
        if conn is None:
            own_conn = _connect()
            conn = own_conn

        _upgrade_original_supplier_orders_for_shipped(conn)
        cols = _columns(conn, "supplier_orders")
        changed = False
        if "expected_date" not in cols:
            conn.execute("ALTER TABLE supplier_orders ADD COLUMN expected_date TEXT;")
            changed = True
        if "received_date" not in cols:
            conn.execute("ALTER TABLE supplier_orders ADD COLUMN received_date TEXT;")
            changed = True
        if changed:
            conn.commit()
        return True
    except sqlite3.Error:
        logger.exception("Could not apply supplier-order compatibility updates")
        try:
            conn.rollback()
        except Exception:
            pass
        return False
    finally:
        if own_conn is not None:
            own_conn.close()


def _supplier_active(conn, supplier_id):
    row = conn.execute(
        "SELECT supplier_name, active FROM suppliers WHERE supplier_id=?;", (supplier_id,)
    ).fetchone()
    if not row:
        return None, "The selected supplier could not be found."
    if not bool(row["active"]):
        return None, "Reactivate this supplier before creating an order."
    return row, None


def _book_info(conn, book_id):
    book_cols = _columns(conn, "books")
    if "author" in book_cols:
        row = conn.execute(
            "SELECT book_id,isbn,title,author,quantity,active FROM books WHERE book_id=?;",
            (book_id,),
        ).fetchone()
        if not row:
            return None, "One of the selected books could not be found."
        if not bool(row["active"]):
            return None, f'"{row["title"]}" is inactive and cannot be ordered.'
        return {
            "book_id": row["book_id"], "isbn": row["isbn"], "title": row["title"],
            "author": row["author"], "quantity": row["quantity"], "active": True,
        }, None

    # Amanda revised structure: author and stock live in related tables.
    if _table_exists(conn, "book_authors") and _table_exists(conn, "authors"):
        row = conn.execute(
            "SELECT b.book_id,b.isbn,b.title,COALESCE(GROUP_CONCAT(a.author_name, ', '),'') AS author "
            "FROM books b LEFT JOIN book_authors ba ON ba.book_id=b.book_id "
            "LEFT JOIN authors a ON a.author_id=ba.author_id WHERE b.book_id=? GROUP BY b.book_id;",
            (book_id,),
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT book_id,isbn,title,'' AS author FROM books WHERE book_id=?;", (book_id,)
        ).fetchone()
    if not row:
        return None, "One of the selected books could not be found."

    qty = 0
    active = True
    if _table_exists(conn, "inventory"):
        inv = conn.execute(
            "SELECT i.quantity_on_hand, s.status_name FROM inventory i "
            "LEFT JOIN inventory_statuses s ON s.inventory_status_id=i.inventory_status_id "
            "WHERE i.book_id=?;", (book_id,)
        ).fetchone()
        if inv:
            qty = inv["quantity_on_hand"]
            active = (inv["status_name"] or "") != "discontinued"
    if not active:
        return None, f'"{row["title"]}" is discontinued and cannot be ordered.'
    return {
        "book_id": row["book_id"], "isbn": row["isbn"], "title": row["title"],
        "author": row["author"], "quantity": qty, "active": True,
    }, None


def _cost_to_storage(schema, cents):
    return float((Decimal(cents) / Decimal(100)).quantize(Decimal("0.01"))) if schema["cost"] == "unit_cost" else cents


def _cost_from_storage(schema, value):
    if value is None:
        return 0
    if schema["cost"] == "unit_cost":
        return int((Decimal(str(value)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    return int(value)


def _friendly_status(status):
    labels = {
        "draft": "Draft", "submitted": "Submitted", "pending": "Pending",
        "ordered": "Ordered", "shipped": "Shipped", "partially_received": "Partially Received",
        "received": "Received", "cancelled": "Cancelled",
    }
    return labels.get(status, str(status).replace("_", " ").title())


# ---------------------------------------------------------------------------
# Lookup functions used by S1-T09 GUI
# ---------------------------------------------------------------------------
def list_active_suppliers():
    _, _, err = _authorize("view")
    if err:
        return False, err, []
    conn = None
    try:
        conn = _connect()
        rows = conn.execute(
            "SELECT supplier_id,supplier_name FROM suppliers WHERE active=1 "
            "ORDER BY supplier_name COLLATE NOCASE;"
        ).fetchall()
        return True, "", [dict(r) for r in rows]
    except sqlite3.Error:
        logger.exception("Database error loading suppliers for orders")
        return False, _GENERIC_READ_ERROR, []
    finally:
        if conn is not None:
            conn.close()


def list_orderable_books(filter_text=""):
    """Small inventory lookup needed by S1-T09; not a replacement for S1-T06."""
    _, _, err = _authorize("view")
    if err:
        return False, err, []
    text = str(filter_text or "").strip()
    if len(text) > 255 or _CONTROL_CHARS.search(text):
        return False, "Book filter is not valid.", []

    conn = None
    try:
        conn = _connect()
        book_cols = _columns(conn, "books")
        params = []
        where = ""
        if text:
            escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            pattern = f"%{escaped}%"
            params = [pattern, pattern, pattern]

        if "author" in book_cols:
            sql = "SELECT book_id,isbn,title,author,quantity,active FROM books WHERE active=1"
            if text:
                sql += " AND (title LIKE ? ESCAPE '\\' OR author LIKE ? ESCAPE '\\' OR isbn LIKE ? ESCAPE '\\')"
            sql += " ORDER BY title COLLATE NOCASE, author COLLATE NOCASE;"
            rows = conn.execute(sql, params).fetchall()
            data = [
                {"book_id": r["book_id"], "isbn": r["isbn"], "title": r["title"],
                 "author": r["author"], "quantity": r["quantity"]}
                for r in rows
            ]
            return True, "", data

        sql = (
            "SELECT b.book_id,b.isbn,b.title,COALESCE(GROUP_CONCAT(DISTINCT a.author_name),'') AS author, "
            "COALESCE(i.quantity_on_hand,0) AS quantity, COALESCE(s.status_name,'') AS inventory_status "
            "FROM books b LEFT JOIN book_authors ba ON ba.book_id=b.book_id "
            "LEFT JOIN authors a ON a.author_id=ba.author_id "
            "LEFT JOIN inventory i ON i.book_id=b.book_id "
            "LEFT JOIN inventory_statuses s ON s.inventory_status_id=i.inventory_status_id WHERE 1=1"
        )
        if text:
            sql += " AND (b.title LIKE ? ESCAPE '\\' OR COALESCE(a.author_name,'') LIKE ? ESCAPE '\\' OR b.isbn LIKE ? ESCAPE '\\')"
        sql += " GROUP BY b.book_id HAVING inventory_status <> 'discontinued' OR inventory_status='' ORDER BY b.title COLLATE NOCASE;"
        rows = conn.execute(sql, params).fetchall()
        return True, "", [
            {"book_id": r["book_id"], "isbn": r["isbn"], "title": r["title"],
             "author": r["author"], "quantity": r["quantity"]}
            for r in rows
        ]
    except sqlite3.Error:
        logger.exception("Database error loading books for supplier order")
        return False, "Could not load books for the supplier order.", []
    finally:
        if conn is not None:
            conn.close()


# ---------------------------------------------------------------------------
# Order creation and reading
# ---------------------------------------------------------------------------
def create_order(supplier_id, expected_date, items: Iterable[Mapping]):
    user_id, _, err = _authorize("manage")
    if err:
        return False, err, None
    supplier_id, err = _parse_id(supplier_id, "supplier")
    if err:
        return False, err, None
    expected_date, err = _normalize_expected_date(expected_date)
    if err:
        return False, err, None

    try:
        raw_items = list(items or [])
    except TypeError:
        return False, "Add at least one book to the supplier order.", None
    if not raw_items:
        return False, "Add at least one book to the supplier order.", None

    clean_items = []
    seen_books = set()
    for raw in raw_items:
        book_id, err = _parse_id(raw.get("book_id"), "book")
        if err:
            return False, err, None
        if book_id in seen_books:
            return False, "Each book can appear only once on a supplier order.", None
        seen_books.add(book_id)
        qty, err = _positive_int(raw.get("quantity"), "Quantity ordered")
        if err:
            return False, err, None
        cost_cents, err = _nonnegative_money_to_cents(raw.get("unit_cost"))
        if err:
            return False, err, None
        clean_items.append((book_id, qty, cost_cents))

    conn = None
    try:
        conn = _connect()
        ensure_order_compatibility(conn)
        schema = _order_schema(conn)
        with conn:
            _, err = _supplier_active(conn, supplier_id)
            if err:
                return False, err, None
            for book_id, _, _ in clean_items:
                _, err = _book_info(conn, book_id)
                if err:
                    return False, err, None

            order_cols = ["supplier_id", "ordered_by", "status"]
            values = [supplier_id, user_id, schema["initial_status"]]
            placeholders = ["?", "?", "?"]
            if schema["expected_date"]:
                order_cols.append(schema["expected_date"])
                values.append(expected_date)
                placeholders.append("?")
            cur = conn.execute(
                f"INSERT INTO supplier_orders ({','.join(order_cols)}) VALUES ({','.join(placeholders)});",
                values,
            )
            order_id = cur.lastrowid
            for book_id, qty, cost_cents in clean_items:
                conn.execute(
                    f"INSERT INTO supplier_order_items "
                    f"(supplier_order_id,book_id,{schema['qty_ordered']},{schema['qty_received']},{schema['cost']}) "
                    "VALUES (?,?,?,0,?);",
                    (order_id, book_id, qty, _cost_to_storage(schema, cost_cents)),
                )
        logger.info("Supplier order created: order_id=%s by user_id=%s", order_id, user_id)
        return True, f"Supplier order #{order_id} was created.", order_id
    except sqlite3.IntegrityError:
        logger.exception("Integrity error creating supplier order")
        return False, "The supplier order conflicts with existing data. No order was created.", None
    except sqlite3.Error:
        logger.exception("Database error creating supplier order")
        return False, _GENERIC_SAVE_ERROR, None
    finally:
        if conn is not None:
            conn.close()


def list_orders(filter_text="", status="all"):
    _, _, err = _authorize("view")
    if err:
        return False, err, []
    text = str(filter_text or "").strip()
    if len(text) > 255 or _CONTROL_CHARS.search(text):
        return False, "Order filter is not valid.", []

    conn = None
    try:
        conn = _connect()
        ensure_order_compatibility(conn)
        schema = _order_schema(conn)
        sql = (
            f"SELECT o.supplier_order_id,o.supplier_id,s.supplier_name,o.{schema['order_date']} AS order_date,"
            f"o.{schema['expected_date']} AS expected_date,o.status "
            "FROM supplier_orders o JOIN suppliers s ON s.supplier_id=o.supplier_id WHERE 1=1"
        )
        params = []
        if status and status != "all":
            sql += " AND o.status=?"
            params.append(status)
        if text:
            escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            pattern = f"%{escaped}%"
            if text.isdigit():
                sql += " AND (s.supplier_name LIKE ? ESCAPE '\\' COLLATE NOCASE OR o.supplier_order_id=?)"
                params.extend([pattern, int(text)])
            else:
                sql += " AND s.supplier_name LIKE ? ESCAPE '\\' COLLATE NOCASE"
                params.append(pattern)
        sql += f" ORDER BY o.{schema['order_date']} DESC,o.supplier_order_id DESC;"
        rows = conn.execute(sql, params).fetchall()
        data = []
        for r in rows:
            total = _order_total_cents(conn, r["supplier_order_id"], schema)
            data.append({
                "supplier_order_id": r["supplier_order_id"],
                "supplier_id": r["supplier_id"],
                "supplier_name": r["supplier_name"],
                "order_date": r["order_date"],
                "expected_date": r["expected_date"],
                "status": r["status"],
                "status_label": _friendly_status(r["status"]),
                "total_cents": total,
                "total": f"${total/100:,.2f}",
            })
        return True, f"{len(data)} order(s) found.", data
    except sqlite3.Error:
        logger.exception("Database error listing supplier orders")
        return False, _GENERIC_READ_ERROR, []
    finally:
        if conn is not None:
            conn.close()


def _order_total_cents(conn, order_id, schema):
    rows = conn.execute(
        f"SELECT {schema['qty_ordered']} AS qty,{schema['cost']} AS cost "
        "FROM supplier_order_items WHERE supplier_order_id=?;", (order_id,)
    ).fetchall()
    return sum(int(r["qty"]) * _cost_from_storage(schema, r["cost"]) for r in rows)


def get_order(order_id):
    _, _, err = _authorize("view")
    if err:
        return False, err, None
    order_id, err = _parse_id(order_id, "supplier order")
    if err:
        return False, err, None

    conn = None
    try:
        conn = _connect()
        ensure_order_compatibility(conn)
        schema = _order_schema(conn)
        received_expr = f"o.{schema['received_date']}" if schema["received_date"] else "NULL"
        order = conn.execute(
            f"SELECT o.supplier_order_id,o.supplier_id,s.supplier_name,o.ordered_by,"
            f"o.{schema['order_date']} AS order_date,o.{schema['expected_date']} AS expected_date,"
            f"{received_expr} AS received_date,o.status,u.username "
            "FROM supplier_orders o JOIN suppliers s ON s.supplier_id=o.supplier_id "
            "LEFT JOIN users u ON u.user_id=o.ordered_by WHERE o.supplier_order_id=?;",
            (order_id,),
        ).fetchone()
        if not order:
            return False, "The selected supplier order could not be found.", None

        book_cols = _columns(conn, "books")
        if "author" in book_cols:
            item_rows = conn.execute(
                f"SELECT i.supplier_order_item_id,i.book_id,b.isbn,b.title,b.author,"
                f"i.{schema['qty_ordered']} AS quantity_ordered,i.{schema['qty_received']} AS quantity_received,"
                f"i.{schema['cost']} AS unit_cost FROM supplier_order_items i "
                "JOIN books b ON b.book_id=i.book_id WHERE i.supplier_order_id=? "
                "ORDER BY b.title COLLATE NOCASE;", (order_id,)
            ).fetchall()
        else:
            item_rows = conn.execute(
                f"SELECT i.supplier_order_item_id,i.book_id,b.isbn,b.title,"
                f"COALESCE(GROUP_CONCAT(DISTINCT a.author_name),'') AS author,"
                f"i.{schema['qty_ordered']} AS quantity_ordered,i.{schema['qty_received']} AS quantity_received,"
                f"i.{schema['cost']} AS unit_cost FROM supplier_order_items i "
                "JOIN books b ON b.book_id=i.book_id LEFT JOIN book_authors ba ON ba.book_id=b.book_id "
                "LEFT JOIN authors a ON a.author_id=ba.author_id WHERE i.supplier_order_id=? "
                "GROUP BY i.supplier_order_item_id ORDER BY b.title COLLATE NOCASE;", (order_id,)
            ).fetchall()

        items = []
        for r in item_rows:
            cost_cents = _cost_from_storage(schema, r["unit_cost"])
            ordered = int(r["quantity_ordered"])
            received = int(r["quantity_received"])
            items.append({
                "supplier_order_item_id": r["supplier_order_item_id"],
                "book_id": r["book_id"], "isbn": r["isbn"], "title": r["title"],
                "author": r["author"], "quantity_ordered": ordered,
                "quantity_received": received, "remaining": ordered - received,
                "unit_cost_cents": cost_cents, "unit_cost": f"${cost_cents/100:,.2f}",
                "line_total_cents": ordered * cost_cents,
                "line_total": f"${ordered*cost_cents/100:,.2f}",
            })
        data = dict(order)
        data["status_label"] = _friendly_status(data["status"])
        data["items"] = items
        total = sum(i["line_total_cents"] for i in items)
        data["total_cents"] = total
        data["total"] = f"${total/100:,.2f}"
        data["supports_shipped"] = schema["supports_shipped"]
        data["ordered_status"] = schema["ordered_status"]
        return True, "Order loaded.", data
    except sqlite3.Error:
        logger.exception("Database error loading supplier order id=%s", order_id)
        return False, _GENERIC_READ_ERROR, None
    finally:
        if conn is not None:
            conn.close()


# ---------------------------------------------------------------------------
# Status changes
# ---------------------------------------------------------------------------
def mark_ordered(order_id):
    return _change_status(order_id, "ordered")


def mark_shipped(order_id):
    return _change_status(order_id, "shipped")


def cancel_order(order_id):
    return _change_status(order_id, "cancelled")


def _change_status(order_id, action):
    user_id, _, err = _authorize("manage")
    if err:
        return False, err, None
    order_id, err = _parse_id(order_id, "supplier order")
    if err:
        return False, err, None

    conn = None
    try:
        conn = _connect()
        ensure_order_compatibility(conn)
        schema = _order_schema(conn)
        with conn:
            row = conn.execute("SELECT status FROM supplier_orders WHERE supplier_order_id=?;", (order_id,)).fetchone()
            if not row:
                return False, "The selected supplier order could not be found.", None
            current = row["status"]

            if action == "ordered":
                target = schema["ordered_status"]
                if current != schema["initial_status"]:
                    return False, f"Only {_friendly_status(schema['initial_status'])} orders can be marked {_friendly_status(target)}.", None
            elif action == "shipped":
                if not schema["supports_shipped"]:
                    return False, "The current shared schema does not include a Shipped status. This becomes available with the revised group schema.", None
                target = "shipped"
                if current != schema["ordered_status"]:
                    return False, "Only Ordered supplier orders can be marked Shipped.", None
            elif action == "cancelled":
                target = "cancelled"
                if current in ("received", "cancelled"):
                    return False, f"A {_friendly_status(current)} order cannot be cancelled.", None
                received = conn.execute(
                    f"SELECT COALESCE(SUM({schema['qty_received']}),0) FROM supplier_order_items WHERE supplier_order_id=?;",
                    (order_id,),
                ).fetchone()[0]
                if int(received or 0) > 0:
                    return False, "An order with received inventory cannot be cancelled.", None
            else:
                return False, "That status change is not supported.", None

            conn.execute("UPDATE supplier_orders SET status=? WHERE supplier_order_id=?;", (target, order_id))
        logger.info("Supplier order status changed: order_id=%s %s->%s by user_id=%s", order_id, current, target, user_id)
        return True, f"Order #{order_id} is now {_friendly_status(target)}.", target
    except sqlite3.Error:
        logger.exception("Database error changing supplier order status id=%s", order_id)
        return False, _GENERIC_SAVE_ERROR, None
    finally:
        if conn is not None:
            conn.close()


# ---------------------------------------------------------------------------
# Receiving and inventory integration
# ---------------------------------------------------------------------------
def _inventory_status_id(conn, quantity, reorder_level=0):
    if not _table_exists(conn, "inventory_statuses"):
        return None
    name = "out_of_stock" if quantity <= 0 else ("low_stock" if quantity <= reorder_level else "in_stock")
    row = conn.execute("SELECT inventory_status_id FROM inventory_statuses WHERE status_name=?;", (name,)).fetchone()
    if not row:
        conn.execute("INSERT INTO inventory_statuses(status_name) VALUES (?);", (name,))
        return conn.execute("SELECT last_insert_rowid();").fetchone()[0]
    return row[0]


def _increment_inventory(conn, book_id, qty, user_id, order_id):
    book_cols = _columns(conn, "books")
    if "quantity" in book_cols:
        row = conn.execute("SELECT title,quantity,active FROM books WHERE book_id=?;", (book_id,)).fetchone()
        if not row:
            raise ValueError("One of the ordered books no longer exists.")
        if not bool(row["active"]):
            raise ValueError(f'Reactivate "{row["title"]}" before receiving it into inventory.')
        conn.execute("UPDATE books SET quantity=quantity+? WHERE book_id=?;", (qty, book_id))
        if _table_exists(conn, "inventory_adjustments"):
            conn.execute(
                "INSERT INTO inventory_adjustments(book_id,adjusted_by,change_qty,reason) VALUES (?,?,?,?);",
                (book_id, user_id, qty, f"Supplier order #{order_id} received"),
            )
        return

    # Amanda revised inventory structure.
    if not _table_exists(conn, "inventory"):
        raise ValueError("Inventory table is not available in the current database.")
    row = conn.execute(
        "SELECT quantity_on_hand,reorder_level,inventory_status_id FROM inventory WHERE book_id=?;",
        (book_id,),
    ).fetchone()
    if row:
        current_status = None
        if _table_exists(conn, "inventory_statuses"):
            s = conn.execute(
                "SELECT status_name FROM inventory_statuses WHERE inventory_status_id=?;",
                (row["inventory_status_id"],),
            ).fetchone()
            current_status = s[0] if s else None
        if current_status == "discontinued":
            title = conn.execute("SELECT title FROM books WHERE book_id=?;", (book_id,)).fetchone()[0]
            raise ValueError(f'Reactivate "{title}" before receiving it into inventory.')
        new_qty = int(row["quantity_on_hand"]) + qty
        status_id = _inventory_status_id(conn, new_qty, int(row["reorder_level"]))
        conn.execute(
            "UPDATE inventory SET quantity_on_hand=?, inventory_status_id=?, last_updated=CURRENT_TIMESTAMP WHERE book_id=?;",
            (new_qty, status_id, book_id),
        )
    else:
        status_id = _inventory_status_id(conn, qty, 0)
        conn.execute(
            "INSERT INTO inventory(book_id,inventory_status_id,quantity_on_hand,reorder_level) VALUES (?,?,?,0);",
            (book_id, status_id, qty),
        )


def receive_order(order_id, receipts: Optional[Mapping[int, int]] = None):
    """
    Receive quantities against an existing supplier order in one transaction.

    receipts maps book_id -> quantity being received now. When receipts is None,
    all remaining quantities are received. The item's received quantity prevents
    the same units from being added to inventory more than once.
    """
    user_id, _, err = _authorize("manage")
    if err:
        return False, err, None
    order_id, err = _parse_id(order_id, "supplier order")
    if err:
        return False, err, None

    conn = None
    try:
        conn = _connect()
        ensure_order_compatibility(conn)
        schema = _order_schema(conn)
        with conn:
            order = conn.execute("SELECT status FROM supplier_orders WHERE supplier_order_id=?;", (order_id,)).fetchone()
            if not order:
                return False, "The selected supplier order could not be found.", None
            status = order["status"]
            allowed = {schema["ordered_status"], "partially_received"}
            if schema["supports_shipped"]:
                allowed.add("shipped")
            if status == "received":
                return False, "This supplier order has already been fully received.", None
            if status == "cancelled":
                return False, "A cancelled supplier order cannot be received.", None
            if status not in allowed:
                return False, f"Mark this order {_friendly_status(schema['ordered_status'])} before receiving inventory.", None

            rows = conn.execute(
                f"SELECT supplier_order_item_id,book_id,{schema['qty_ordered']} AS ordered_qty,"
                f"{schema['qty_received']} AS received_qty FROM supplier_order_items "
                "WHERE supplier_order_id=? ORDER BY supplier_order_item_id;", (order_id,)
            ).fetchall()
            if not rows:
                return False, "This supplier order does not contain any books.", None

            remaining_by_book = {int(r["book_id"]): int(r["ordered_qty"]) - int(r["received_qty"]) for r in rows}
            if receipts is None:
                clean_receipts = {book_id: remaining for book_id, remaining in remaining_by_book.items() if remaining > 0}
            else:
                clean_receipts = {}
                for raw_book, raw_qty in dict(receipts).items():
                    book_id, err = _parse_id(raw_book, "book")
                    if err:
                        return False, err, None
                    if book_id not in remaining_by_book:
                        return False, "A received book is not part of this supplier order.", None
                    qty, err = _positive_int(raw_qty, "Quantity received")
                    if err:
                        return False, err, None
                    if qty > remaining_by_book[book_id]:
                        return False, f"Cannot receive {qty}; only {remaining_by_book[book_id]} remain for one of the books.", None
                    clean_receipts[book_id] = qty

            if not clean_receipts:
                return False, "Enter at least one quantity to receive.", None

            # Validate every line first so no inventory is updated before all input is known-good.
            for book_id, qty in clean_receipts.items():
                if qty < 1 or qty > remaining_by_book[book_id]:
                    return False, "One of the received quantities is not valid.", None
                _, book_err = _book_info(conn, book_id)
                if book_err:
                    return False, book_err, None

            for book_id, qty in clean_receipts.items():
                cur = conn.execute(
                    f"UPDATE supplier_order_items SET {schema['qty_received']}={schema['qty_received']}+? "
                    f"WHERE supplier_order_id=? AND book_id=? AND {schema['qty_received']}+? <= {schema['qty_ordered']};",
                    (qty, order_id, book_id, qty),
                )
                if cur.rowcount != 1:
                    raise sqlite3.IntegrityError("received quantity changed during update")
                _increment_inventory(conn, book_id, qty, user_id, order_id)

            totals = conn.execute(
                f"SELECT COALESCE(SUM({schema['qty_ordered']}),0) AS ordered_total,"
                f"COALESCE(SUM({schema['qty_received']}),0) AS received_total "
                "FROM supplier_order_items WHERE supplier_order_id=?;", (order_id,)
            ).fetchone()
            fully_received = int(totals["received_total"]) == int(totals["ordered_total"])
            new_status = "received" if fully_received else "partially_received"
            if fully_received and schema["received_date"]:
                conn.execute(
                    f"UPDATE supplier_orders SET status=?, {schema['received_date']}=? WHERE supplier_order_id=?;",
                    (new_status, date.today().isoformat(), order_id),
                )
            else:
                conn.execute("UPDATE supplier_orders SET status=? WHERE supplier_order_id=?;", (new_status, order_id))

        qty_received_now = sum(clean_receipts.values())
        logger.info("Supplier order received: order_id=%s qty=%s status=%s by user_id=%s", order_id, qty_received_now, new_status, user_id)
        return True, f"Received {qty_received_now} item(s) for order #{order_id}. Status: {_friendly_status(new_status)}.", new_status
    except ValueError as exc:
        # Raised by inventory compatibility checks inside the transaction.
        if conn is not None:
            conn.rollback()
        return False, str(exc), None
    except sqlite3.Error:
        logger.exception("Database error receiving supplier order id=%s", order_id)
        return False, _GENERIC_RECEIVE_ERROR, None
    finally:
        if conn is not None:
            conn.close()


def available_statuses():
    """Return statuses supported by the database currently connected."""
    _, _, err = _authorize("view")
    if err:
        return False, err, []
    conn = None
    try:
        conn = _connect()
        ensure_order_compatibility(conn)
        schema = _order_schema(conn)
        statuses = [schema["initial_status"], schema["ordered_status"]]
        if schema["supports_shipped"]:
            statuses.append("shipped")
        statuses += ["partially_received", "received", "cancelled"]
        return True, "", statuses
    except sqlite3.Error:
        return False, _GENERIC_READ_ERROR, []
    finally:
        if conn is not None:
            conn.close()
