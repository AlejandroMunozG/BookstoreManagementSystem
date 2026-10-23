"""Bookstore Management System - Sprint 2 inventory reporting (S2-T03)."""
from __future__ import annotations

import csv
import logging
import os
import sqlite3

import auth_service
import database

logger = logging.getLogger("bookstore.inventory_reports")

FILTERS = ("All", "In Stock", "Low Stock", "Out of Stock", "Inactive")


def _authorize_owner():
    user = auth_service.get_current_user() or {}
    if not user.get("user_id"):
        return False, "You must be signed in to view inventory reports."
    if str(user.get("role") or "").lower() != "owner":
        logger.warning("Inventory report access denied user_id=%s role=%s", user.get("user_id"), user.get("role"))
        return False, "Only the owner role can access inventory reports."
    return True, ""


def _availability(status_name, quantity, reorder_level):
    status = str(status_name or "").lower()
    if status == "discontinued": return "Inactive"
    qty = int(quantity or 0)
    reorder = int(reorder_level or 0)
    if qty <= 0: return "Out of Stock"
    if qty <= reorder: return "Low Stock"
    return "In Stock"


def get_inventory_report(status_filter="All"):
    ok, msg = _authorize_owner()
    if not ok:
        return False, msg, {"rows": [], "summary": {}}
    raw_label = str(status_filter or "All").strip()
    choices = {item.casefold(): item for item in FILTERS}
    label = choices.get(raw_label.casefold())
    if label is None:
        return False, "Choose a valid inventory report filter.", {"rows": [], "summary": {}}

    conn = None
    try:
        conn = database.get_connection()
        rows = conn.execute(
            """SELECT b.book_id,b.isbn,b.title,
                      COALESCE((SELECT GROUP_CONCAT(a.author_name, ', ') FROM book_authors ba JOIN authors a ON a.author_id=ba.author_id WHERE ba.book_id=b.book_id),'') AS author,
                      COALESCE(i.quantity_on_hand,0) AS quantity,
                      COALESCE(i.reorder_level,0) AS reorder_level,
                      COALESCE(s.status_name,'out_of_stock') AS status_name,
                      COALESCE((SELECT cp.sale_price FROM customer_pricing cp WHERE cp.book_id=b.book_id
                                AND date(cp.effective_from)<=date('now')
                                AND (cp.effective_to IS NULL OR date(cp.effective_to)>=date('now'))
                                ORDER BY date(cp.effective_from) DESC,cp.customer_price_id DESC LIMIT 1),0) AS sale_price
               FROM books b
               LEFT JOIN inventory i ON i.book_id=b.book_id
               LEFT JOIN inventory_statuses s ON s.inventory_status_id=i.inventory_status_id
               ORDER BY b.title COLLATE NOCASE,b.book_id;"""
        ).fetchall()
        data = []
        for r in rows:
            availability = _availability(r["status_name"], r["quantity"], r["reorder_level"])
            if label != "All" and availability != label:
                continue
            cents = int(round(float(r["sale_price"] or 0) * 100))
            qty = int(r["quantity"] or 0)
            data.append({
                "book_id": int(r["book_id"]), "isbn": r["isbn"], "title": r["title"],
                "author": r["author"] or "Unknown", "price_cents": cents,
                "price": f"${cents/100:,.2f}", "quantity": qty,
                "reorder_level": int(r["reorder_level"] or 0), "availability": availability,
                "retail_value_cents": cents * qty,
            })
        summary = {
            "titles": len(data),
            "units": sum(r["quantity"] for r in data),
            "retail_value_cents": sum(r["retail_value_cents"] for r in data),
        }
        return True, f"{len(data)} inventory record(s) found.", {"rows": data, "summary": summary}
    except sqlite3.Error:
        logger.exception("Database error creating inventory report")
        return False, "Could not create the inventory report right now.", {"rows": [], "summary": {}}
    finally:
        if conn is not None:
            conn.close()


def export_inventory_report(file_path, status_filter="All"):
    ok, msg, report = get_inventory_report(status_filter)
    if not ok:
        return False, msg, None
    path = str(file_path or "").strip()
    if not path:
        return False, "Choose a CSV file location first.", None
    if not path.lower().endswith(".csv"):
        path += ".csv"
    try:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["ISBN", "Title", "Author", "Price", "Quantity", "Reorder Level", "Availability"])
            for r in report["rows"]:
                writer.writerow([r["isbn"], r["title"], r["author"], f"{r['price_cents']/100:.2f}", r["quantity"], r["reorder_level"], r["availability"]])
        logger.info("Inventory report exported path=%s", path)
        return True, f"Inventory report exported to {path}", path
    except OSError:
        logger.exception("Could not export inventory report")
        return False, "The report could not be written to that location.", None
