"""
Bookstore Management System
Module: audit_service.py
Author: Alejandro Munoz Garcia (Scrum Master)
Sprint: Sprint 2 (October 20–November 2, 2026)
Task: S2-T06 (EP-14) - Implement audit logging.
Description: Centralized audit logging for login successes/failures, access violations,
             sales transactions, inventory changes, role/user changes, order status
             changes, and backup/restore operations. Never stores passwords or secrets.
"""

from __future__ import annotations

import csv
import logging
import os
import re
import sqlite3
from datetime import datetime, timezone

import database

# Configure file-based security/audit logger
LOG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "security.log")
logging.basicConfig(
    filename=LOG_FILE,
    level=logging.INFO,
    format="%(asctime)s - SECURITY - %(levelname)s - %(message)s",
)
logger = logging.getLogger("bookstore.audit")

CATEGORIES = (
    "All",
    "AUTH",
    "ACCESS_DENIED",
    "ROLE_CHANGE",
    "SALE",
    "INVENTORY",
    "ORDER",
    "BACKUP",
)

# Sensitive patterns that must never appear in audit details
_SECRET_PATTERNS = re.compile(
    r"(password\s*[=:]\s*\S+|password_hash\s*[=:]\s*\S+)",
    re.IGNORECASE,
)


def sanitize_details(details: str) -> str:
    """Redact any accidental password/hash tokens and strip control characters."""
    if not details:
        return ""
    cleaned = _SECRET_PATTERNS.sub("[REDACTED]", str(details))
    cleaned = re.sub(r"[\x00-\x1f\x7f]+", " ", cleaned).strip()
    return cleaned[:500]


def ensure_audit_infrastructure(conn: sqlite3.Connection) -> None:
    """Creates the central audit_logs table and database triggers if not present."""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS audit_logs (
            audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
            logged_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            category TEXT NOT NULL,
            action TEXT NOT NULL,
            actor_user_id INTEGER,
            actor_username TEXT,
            result TEXT NOT NULL DEFAULT 'SUCCESS',
            details TEXT
        );

        CREATE INDEX IF NOT EXISTS idx_audit_logs_time
            ON audit_logs(logged_at DESC, audit_id DESC);
        CREATE INDEX IF NOT EXISTS idx_audit_logs_category
            ON audit_logs(category);

        -- Automatic trigger: Sales completed (customer_orders INSERT)
        CREATE TRIGGER IF NOT EXISTS trg_audit_sale_insert
        AFTER INSERT ON customer_orders
        BEGIN
            INSERT INTO audit_logs (category, action, actor_user_id, actor_username, result, details)
            VALUES (
                'SALE',
                'SALE_RECORDED',
                NULL,
                'application',
                'SUCCESS',
                'Customer order #' || NEW.customer_order_id || ' created with status=' || NEW.order_status
            );
        END;

        -- Automatic trigger: Inventory stock adjustments (inventory_adjustments INSERT)
        CREATE TRIGGER IF NOT EXISTS trg_audit_inventory_adjustment
        AFTER INSERT ON inventory_adjustments
        BEGIN
            INSERT INTO audit_logs (category, action, actor_user_id, actor_username, result, details)
            VALUES (
                'INVENTORY',
                'STOCK_ADJUSTED',
                NEW.adjusted_by,
                COALESCE((SELECT username FROM users WHERE user_id = NEW.adjusted_by), 'user#' || NEW.adjusted_by),
                'SUCCESS',
                'Book #' || NEW.book_id || ' stock change=' || NEW.change_qty || ' (' || NEW.reason || ')'
            );
        END;

        -- Automatic trigger: User role or active status changed (users UPDATE)
        CREATE TRIGGER IF NOT EXISTS trg_audit_user_role_update
        AFTER UPDATE OF role_id, active ON users
        WHEN OLD.role_id <> NEW.role_id OR OLD.active <> NEW.active
        BEGIN
            INSERT INTO audit_logs (category, action, actor_user_id, actor_username, result, details)
            VALUES (
                'ROLE_CHANGE',
                'USER_ROLE_OR_STATUS_UPDATED',
                NEW.user_id,
                NEW.username,
                'SUCCESS',
                'User ' || NEW.username || ' (id=' || NEW.user_id || ') role_id: ' || OLD.role_id || '->' || NEW.role_id
                || ', active: ' || OLD.active || '->' || NEW.active
            );
        END;

        -- Automatic trigger: Supplier order status changes
        CREATE TRIGGER IF NOT EXISTS trg_audit_supplier_order_insert
        AFTER INSERT ON supplier_orders
        BEGIN
            INSERT INTO audit_logs (category, action, actor_user_id, actor_username, result, details)
            VALUES (
                'ORDER',
                'SUPPLIER_ORDER_CREATED',
                NEW.ordered_by,
                COALESCE((SELECT username FROM users WHERE user_id = NEW.ordered_by), 'system'),
                'SUCCESS',
                'Supplier order #' || NEW.supplier_order_id || ' created with status=' || NEW.status
            );
        END;

        CREATE TRIGGER IF NOT EXISTS trg_audit_supplier_order_status
        AFTER UPDATE OF status ON supplier_orders
        WHEN OLD.status <> NEW.status
        BEGIN
            INSERT INTO audit_logs (category, action, actor_user_id, actor_username, result, details)
            VALUES (
                'ORDER',
                'SUPPLIER_ORDER_STATUS_CHANGED',
                NEW.ordered_by,
                COALESCE((SELECT username FROM users WHERE user_id = NEW.ordered_by), 'system'),
                'SUCCESS',
                'Supplier order #' || NEW.supplier_order_id || ' status: ' || OLD.status || '->' || NEW.status
            );
        END;

        -- Automatic trigger: Customer special order status changes
        CREATE TRIGGER IF NOT EXISTS trg_audit_special_order_insert
        AFTER INSERT ON customer_special_orders
        BEGIN
            INSERT INTO audit_logs (category, action, actor_user_id, actor_username, result, details)
            VALUES (
                'ORDER',
                'SPECIAL_ORDER_CREATED',
                NEW.requested_by,
                COALESCE((SELECT username FROM users WHERE user_id = NEW.requested_by), 'system'),
                'SUCCESS',
                'Special order #' || NEW.special_order_id || ' created with status=' || NEW.status
            );
        END;

        CREATE TRIGGER IF NOT EXISTS trg_audit_special_order_status
        AFTER UPDATE OF status ON customer_special_orders
        WHEN OLD.status <> NEW.status
        BEGIN
            INSERT INTO audit_logs (category, action, actor_user_id, actor_username, result, details)
            VALUES (
                'ORDER',
                'SPECIAL_ORDER_STATUS_CHANGED',
                NEW.requested_by,
                COALESCE((SELECT username FROM users WHERE user_id = NEW.requested_by), 'system'),
                'SUCCESS',
                'Special order #' || NEW.special_order_id || ' status: ' || OLD.status || '->' || NEW.status
            );
        END;
        """
    )


def log_event(
    category: str,
    action: str,
    details: str = "",
    result: str = "SUCCESS",
    actor_user_id: int | None = None,
    actor_username: str | None = None,
    conn: sqlite3.Connection | None = None,
) -> None:
    """Writes a structured audit entry to both security.log and the audit_logs table."""
    safe_category = (category or "GENERAL").strip().upper()
    safe_action = (action or "EVENT").strip().upper()
    safe_result = (result or "SUCCESS").strip().upper()
    safe_details = sanitize_details(details)
    actor_label = actor_username or (f"user#{actor_user_id}" if actor_user_id else "anonymous")

    # 1. File log (security.log)
    log_line = (
        f"[{safe_category}] action={safe_action} actor={actor_label} "
        f"result={safe_result} details={safe_details}"
    )
    if safe_result in ("FAILURE", "DENIED", "ERROR"):
        logger.warning(log_line)
    else:
        logger.info(log_line)

    # 2. Database table (audit_logs)
    own_conn = False
    try:
        if conn is None:
            conn = database.get_connection()
            own_conn = True
        ensure_audit_infrastructure(conn)
        conn.execute(
            """
            INSERT INTO audit_logs (category, action, actor_user_id, actor_username, result, details)
            VALUES (?, ?, ?, ?, ?, ?);
            """,
            (safe_category, safe_action, actor_user_id, actor_label, safe_result, safe_details),
        )
        if own_conn:
            conn.commit()
    except sqlite3.Error:
        # Never crash business workflows if the database is locked or unavailable during logging
        logger.exception("Could not write audit event to database")
    finally:
        if own_conn and conn is not None:
            conn.close()


def list_audit_logs(category_filter: str = "All", search_text: str = "", limit: int = 200):
    """Owner-only query to view audit logs in the GUI or tests."""
    import auth_service

    ok, msg = auth_service.authorize_action("audit.view")
    if not ok:
        return False, msg, []

    cat = str(category_filter or "All").strip()
    if cat not in CATEGORIES and cat.upper() not in CATEGORIES:
        return False, "Choose a valid audit category filter.", []

    text = str(search_text or "").strip()
    if len(text) > 200:
        return False, "Search text must be 200 characters or fewer.", []

    try:
        limit_val = max(1, min(int(limit), 1000))
    except (TypeError, ValueError):
        limit_val = 200

    conn = None
    try:
        conn = database.get_connection()
        ensure_audit_infrastructure(conn)
        sql = """
            SELECT audit_id, logged_at, category, action,
                   COALESCE(actor_username, 'system') AS actor_username,
                   result, COALESCE(details, '') AS details
            FROM audit_logs
            WHERE 1=1
        """
        params = []
        if cat.lower() != "all":
            sql += " AND UPPER(category) = ?"
            params.append(cat.upper())
        if text:
            escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            pattern = f"%{escaped}%"
            sql += (
                " AND (LOWER(action) LIKE LOWER(?) ESCAPE '\\' "
                "OR LOWER(COALESCE(actor_username, '')) LIKE LOWER(?) ESCAPE '\\' "
                "OR LOWER(COALESCE(details, '')) LIKE LOWER(?) ESCAPE '\\')"
            )
            params.extend([pattern, pattern, pattern])

        sql += " ORDER BY audit_id DESC LIMIT ?;"
        params.append(limit_val)
        rows = conn.execute(sql, params).fetchall()
        return True, f"{len(rows)} audit record(s) loaded.", [dict(r) for r in rows]
    except sqlite3.Error:
        logger.exception("Database error reading audit logs")
        return False, "Could not load audit logs right now.", []
    finally:
        if conn is not None:
            conn.close()


def export_audit_logs_csv(file_path: str, category_filter: str = "All", search_text: str = ""):
    """Exports filtered audit logs to a CSV file (Owner only)."""
    ok, msg, rows = list_audit_logs(category_filter, search_text, limit=1000)
    if not ok:
        return False, msg, None

    path = str(file_path or "").strip()
    if not path:
        return False, "Choose a file path for the CSV export.", None
    if not path.lower().endswith(".csv"):
        path += ".csv"

    try:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["Audit ID", "Timestamp", "Category", "Action", "Actor", "Result", "Details"])
            for r in rows:
                writer.writerow([
                    r["audit_id"],
                    r["logged_at"],
                    r["category"],
                    r["action"],
                    r["actor_username"],
                    r["result"],
                    r["details"],
                ])
        import auth_service
        user = auth_service.get_current_user() or {}
        log_event(
            "BACKUP",
            "AUDIT_LOG_EXPORTED",
            f"Exported {len(rows)} audit rows to {os.path.basename(path)}",
            actor_user_id=user.get("user_id"),
            actor_username=user.get("username"),
        )
        return True, f"Exported {len(rows)} audit log(s) to {path}.", path
    except OSError:
        logger.exception("Failed exporting audit logs CSV")
        return False, "Could not write the audit CSV to that location.", None