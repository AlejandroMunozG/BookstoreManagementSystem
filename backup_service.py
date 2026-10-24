"""
Bookstore Management System
Module: backup_service.py
Author: Alejandro Munoz Garcia (Scrum Master)
Sprint: Sprint 2 (October 20–November 2, 2026)
Task: S2-T07 (EP-14) - Create backup and restore procedure.
Description: Protected SQLite backup creation, SHA-256 integrity verification,
             and atomic database restoration with audit logging.
"""

from __future__ import annotations

from datetime import datetime
import hashlib
import logging
import os
import re
import sqlite3
import stat

import audit_service
import auth_service
import database

logger = logging.getLogger("bookstore.backup")

REQUIRED_TABLES = {
    "roles",
    "users",
    "books",
    "inventory",
    "customers",
    "customer_orders",
    "suppliers",
    "supplier_orders",
    "customer_special_orders",
}

RECOVERY_GUIDE_TEXT = (
    "BACKUP SCHEDULE & RECOVERY PROCEDURE (S2-T07 / EP-14)\n"
    "1. Automated / Scheduled Policy: Run daily end-of-day backups before store closing "
    "and immediately prior to schema updates or bulk imports.\n"
    "2. Protected Storage Location: Backups are written to the restricted 'backups/' "
    "directory (chmod 0700 folder, 0600 file permissions) with a paired .sha256 digest.\n"
    "3. Verification Step: Before restoring, run 'Verify Backup' to confirm the SHA-256 "
    "checksum and SQLite PRAGMA integrity_check pass.\n"
    "4. Atomic Recovery Step: Select a verified backup and run 'Restore Selected Backup'. "
    "The system creates a pre-restore safety snapshot, restores all business tables "
    "atomically, and records the recovery event in the audit log."
)


def get_backup_dir() -> str:
    """Returns the protected backup directory path, creating and restricting it if needed."""
    custom_dir = os.environ.get("BOOKSTORE_BACKUP_DIR")
    if custom_dir:
        backup_dir = custom_dir
    else:
        db_dir = os.path.dirname(os.path.abspath(database.DB_NAME))
        backup_dir = os.path.join(db_dir, "backups")

    os.makedirs(backup_dir, exist_ok=True)
    try:
        os.chmod(backup_dir, stat.S_IRWXU)  # 0o700: Owner read/write/execute only
    except OSError:
        pass
    return backup_dir


def _compute_sha256(file_path: str) -> str:
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _restrict_file_permissions(file_path: str) -> None:
    try:
        os.chmod(file_path, stat.S_IRUSR | stat.S_IWUSR)  # 0o600: Owner read/write only
    except OSError:
        pass


def create_backup(label: str = "manual") -> tuple[bool, str, dict | None]:
    """Creates an atomic SQLite backup with a SHA-256 checksum file (Owner only)."""
    ok, msg = auth_service.authorize_action("backup.manage")
    if not ok:
        return False, msg, None

    clean_label = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(label or "manual").strip())[:40] or "manual"
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    filename = f"bookstore_backup_{timestamp}_{clean_label}.db"
    backup_dir = get_backup_dir()
    backup_path = os.path.join(backup_dir, filename)
    checksum_path = backup_path + ".sha256"

    src_conn = None
    dst_conn = None
    try:
        if not os.path.exists(database.DB_NAME):
            database.initialize_db()

        src_conn = database.get_connection()
        dst_conn = sqlite3.connect(backup_path)
        with dst_conn:
            src_conn.backup(dst_conn)
        dst_conn.close()
        dst_conn = None

        _restrict_file_permissions(backup_path)
        digest = _compute_sha256(backup_path)
        with open(checksum_path, "w", encoding="utf-8") as f:
            f.write(f"{digest}  {filename}\n")
        _restrict_file_permissions(checksum_path)

        size_bytes = os.path.getsize(backup_path)
        user = auth_service.get_current_user() or {}
        audit_service.log_event(
            "BACKUP",
            "BACKUP_CREATED",
            f"Created backup {filename} ({size_bytes} bytes, sha256={digest[:12]}...)",
            result="SUCCESS",
            actor_user_id=user.get("user_id"),
            actor_username=user.get("username"),
            conn=src_conn,
        )
        src_conn.commit()
        info = {
            "filename": filename,
            "path": backup_path,
            "sha256": digest,
            "size_bytes": size_bytes,
            "created_at": datetime.now().isoformat(timespec="seconds"),
        }
        return True, f"Backup created: {filename}", info
    except (sqlite3.Error, OSError):
        logger.exception("Backup creation failed")
        return False, "Could not create database backup.", None
    finally:
        if dst_conn is not None:
            dst_conn.close()
        if src_conn is not None:
            src_conn.close()


def verify_backup(backup_path: str) -> tuple[bool, str, dict | None]:
    """Verifies a backup file's SHA-256 digest, SQLite integrity, and required tables."""
    ok, msg = auth_service.authorize_action("backup.manage")
    if not ok:
        return False, msg, None

    path = str(backup_path or "").strip()
    if not path or not os.path.isfile(path):
        return False, "Backup file does not exist.", None

    checksum_path = path + ".sha256"
    actual_sha = _compute_sha256(path)
    if os.path.isfile(checksum_path):
        try:
            with open(checksum_path, "r", encoding="utf-8") as f:
                expected_sha = f.read().strip().split()[0]
            if actual_sha.lower() != expected_sha.lower():
                user = auth_service.get_current_user() or {}
                audit_service.log_event(
                    "BACKUP",
                    "BACKUP_VERIFY_FAILED",
                    f"Checksum mismatch for {os.path.basename(path)}",
                    result="FAILURE",
                    actor_user_id=user.get("user_id"),
                    actor_username=user.get("username"),
                )
                return False, "Backup checksum mismatch! File may be corrupted or tampered with.", None
        except OSError:
            return False, "Could not read backup checksum file.", None

    conn = None
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        integrity = conn.execute("PRAGMA integrity_check;").fetchone()
        if not integrity or str(integrity[0]).lower() != "ok":
            return False, "SQLite integrity check failed on backup file.", None

        tables = {
            r[0]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table';").fetchall()
        }
        missing = REQUIRED_TABLES - tables
        if missing:
            return False, f"Backup is missing required tables: {', '.join(sorted(missing))}.", None

        counts = {}
        for tbl in ("users", "books", "inventory", "customers", "customer_orders", "suppliers"):
            counts[tbl] = conn.execute(f"SELECT COUNT(*) FROM {tbl};").fetchone()[0]

        return True, f"Backup verified (SHA-256 & integrity OK). Books: {counts['books']}, Orders: {counts['customer_orders']}.", {
            "path": path,
            "sha256": actual_sha,
            "counts": counts,
        }
    except sqlite3.Error:
        logger.exception("Error verifying backup file")
        return False, "Backup file is not a valid SQLite database.", None
    finally:
        if conn is not None:
            conn.close()


def restore_backup(backup_path: str) -> tuple[bool, str, dict | None]:
    """Verifies and atomically restores a backup file into the active database (Owner only)."""
    ok, msg = auth_service.authorize_action("backup.manage")
    if not ok:
        return False, msg, None

    valid, verify_msg, meta = verify_backup(backup_path)
    if not valid:
        return False, verify_msg, None

    user = auth_service.get_current_user() or {}
    actor_id = user.get("user_id")
    actor_name = user.get("username")

    # 1. Create a pre-restore safety snapshot if live DB exists
    if os.path.exists(database.DB_NAME):
        create_backup(label="pre_restore_safety")

    src_conn = None
    dst_conn = None
    post_conn = None
    try:
        src_conn = sqlite3.connect(backup_path)
        dst_conn = sqlite3.connect(database.DB_NAME)
        with dst_conn:
            src_conn.backup(dst_conn)
        dst_conn.close()
        dst_conn = None
        src_conn.close()
        src_conn = None

        # Ensure audit infrastructure exists on the restored DB and record the restore event
        post_conn = database.get_connection()
        audit_service.ensure_audit_infrastructure(post_conn)
        audit_service.log_event(
            "BACKUP",
            "BACKUP_RESTORED",
            f"Restored database from {os.path.basename(backup_path)}",
            result="SUCCESS",
            actor_user_id=actor_id,
            actor_username=actor_name,
            conn=post_conn,
        )
        post_conn.commit()

        return (
            True,
            f"Database successfully restored from {os.path.basename(backup_path)}.",
            meta,
        )
    except (sqlite3.Error, OSError):
        logger.exception("Restore failed")
        return False, "Database restore failed. Pre-restore safety backup is preserved.", None
    finally:
        if post_conn is not None:
            post_conn.close()
        if src_conn is not None:
            src_conn.close()
        if dst_conn is not None:
            dst_conn.close()


def list_backups() -> tuple[bool, str, list[dict]]:
    """Lists all backup files in the protected backup directory (Owner only)."""
    ok, msg = auth_service.authorize_action("backup.manage")
    if not ok:
        return False, msg, []

    backup_dir = get_backup_dir()
    items = []
    try:
        for fname in sorted(os.listdir(backup_dir), reverse=True):
            if not fname.endswith(".db"):
                continue
            fpath = os.path.join(backup_dir, fname)
            if not os.path.isfile(fpath):
                continue
            stat_info = os.stat(fpath)
            sha_path = fpath + ".sha256"
            has_sha = os.path.isfile(sha_path)
            items.append({
                "filename": fname,
                "path": fpath,
                "size_bytes": stat_info.st_size,
                "modified_at": datetime.fromtimestamp(stat_info.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                "has_checksum": has_sha,
            })
        return True, f"{len(items)} backup(s) available.", items
    except OSError:
        logger.exception("Could not list backups")
        return False, "Could not list backup directory.", []