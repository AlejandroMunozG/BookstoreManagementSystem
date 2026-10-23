"""Bookstore Management System - Sprint 2 supplier/customer order reports (S2-T05)."""
from __future__ import annotations

import csv
from datetime import date
import logging
import os
import sqlite3

import auth_service
import database
import special_order_service as special

logger = logging.getLogger("bookstore.order_reports")


def _authorize_owner():
    user = auth_service.get_current_user() or {}
    if not user.get("user_id"):
        return False, "You must be signed in to view order reports."
    if str(user.get("role") or "").lower() != "owner":
        logger.warning("Order report access denied user_id=%s role=%s", user.get("user_id"), user.get("role"))
        return False, "Only the owner role can access order reports."
    return True, ""


def _date_filter(start_date, end_date):
    start = str(start_date or "").strip()
    end = str(end_date or "").strip()
    try:
        start_obj = date.fromisoformat(start) if start else None
        end_obj = date.fromisoformat(end) if end else None
    except ValueError:
        return None, None, "Dates must use YYYY-MM-DD."
    if start_obj and end_obj and start_obj > end_obj:
        return None, None, "Start date cannot be after end date."
    return start_obj.isoformat() if start_obj else None, end_obj.isoformat() if end_obj else None, None


def list_suppliers():
    ok, msg = _authorize_owner()
    if not ok: return False, msg, []
    conn = None
    try:
        conn = database.get_connection()
        rows = conn.execute("SELECT supplier_id,supplier_name FROM suppliers ORDER BY supplier_name COLLATE NOCASE;").fetchall()
        return True, "", [dict(r) for r in rows]
    except sqlite3.Error:
        logger.exception("Could not list suppliers for order reports")
        return False, "Could not load suppliers.", []
    finally:
        if conn is not None: conn.close()


def supplier_order_report(supplier_id=None, status="all", start_date="", end_date=""):
    ok, msg = _authorize_owner()
    if not ok: return False, msg, {"rows": [], "summary": {}}
    start, end, err = _date_filter(start_date, end_date)
    if err: return False, err, {"rows": [], "summary": {}}
    valid_statuses = {"all", "pending", "ordered", "shipped", "partially_received", "received", "cancelled"}
    status = str(status or "all").strip().lower()
    if status not in valid_statuses:
        return False, "Choose a valid supplier-order status.", {"rows": [], "summary": {}}
    if supplier_id in ("", None, "all"):
        supplier_id = None
    elif supplier_id is not None:
        try:
            supplier_id = int(supplier_id)
            if supplier_id < 1: raise ValueError
        except (TypeError, ValueError):
            return False, "Choose a valid supplier.", {"rows": [], "summary": {}}

    conn = None
    try:
        conn = database.get_connection()
        sql = """
            SELECT o.supplier_order_id,s.supplier_name,o.order_date,o.expected_date,o.received_date,o.status,
                   COALESCE(SUM(i.quantity_ordered),0) AS quantity_ordered,
                   COALESCE(SUM(i.quantity_received),0) AS quantity_received,
                   COALESCE(SUM(i.quantity_ordered*i.unit_cost),0) AS order_total
            FROM supplier_orders o
            JOIN suppliers s ON s.supplier_id=o.supplier_id
            LEFT JOIN supplier_order_items i ON i.supplier_order_id=o.supplier_order_id
            WHERE 1=1
        """
        params = []
        if supplier_id is not None:
            sql += " AND o.supplier_id=?"; params.append(supplier_id)
        if status != "all":
            sql += " AND o.status=?"; params.append(status)
        if start:
            sql += " AND date(o.order_date)>=date(?)"; params.append(start)
        if end:
            sql += " AND date(o.order_date)<=date(?)"; params.append(end)
        sql += " GROUP BY o.supplier_order_id ORDER BY date(o.order_date) DESC,o.supplier_order_id DESC;"
        rows = conn.execute(sql, params).fetchall()
        data=[]
        for r in rows:
            cents=int(round(float(r["order_total"] or 0)*100))
            data.append({
                "supplier_order_id":int(r["supplier_order_id"]),"supplier_name":r["supplier_name"],
                "order_date":r["order_date"],"expected_date":r["expected_date"] or "",
                "received_date":r["received_date"] or "","status":r["status"],
                "status_label":str(r["status"]).replace("_"," ").title(),
                "quantity_ordered":int(r["quantity_ordered"] or 0),"quantity_received":int(r["quantity_received"] or 0),
                "total_cents":cents,"total":f"${cents/100:,.2f}",
            })
        summary={"orders":len(data),"quantity_ordered":sum(r["quantity_ordered"] for r in data),
                 "quantity_received":sum(r["quantity_received"] for r in data),
                 "total_cents":sum(r["total_cents"] for r in data)}
        return True, f"{len(data)} supplier order(s) found.", {"rows":data,"summary":summary}
    except sqlite3.Error:
        logger.exception("Database error creating supplier-order report")
        return False, "Could not create the supplier-order report.", {"rows": [], "summary": {}}
    finally:
        if conn is not None: conn.close()


def customer_order_report(status="all", start_date="", end_date=""):
    ok, msg = _authorize_owner()
    if not ok: return False, msg, {"rows": [], "summary": {}}
    start, end, err = _date_filter(start_date, end_date)
    if err: return False, err, {"rows": [], "summary": {}}
    status_label = str(status or "all").strip().title()
    db_status = None
    if status_label.lower() != "all":
        if status_label not in special.DISPLAY_TO_DB:
            return False, "Choose a valid customer-order status.", {"rows": [], "summary": {}}
        db_status = special.DISPLAY_TO_DB[status_label]

    conn=None
    try:
        conn=database.get_connection()
        sql="""
            SELECT so.special_order_id,so.request_date,so.needed_by_date,so.status,c.customer_name,
                   soi.requested_title,COALESCE(soi.requested_author,'') AS requested_author,
                   COALESCE(soi.requested_isbn,'') AS requested_isbn,soi.quantity_requested,
                   soi.quantity_received,soi.quantity_fulfilled
            FROM customer_special_orders so
            JOIN customers c ON c.customer_id=so.customer_id
            JOIN customer_special_order_items soi ON soi.special_order_id=so.special_order_id
            WHERE 1=1
        """
        params=[]
        if db_status:
            sql += " AND so.status=?"; params.append(db_status)
        if start:
            sql += " AND date(so.request_date)>=date(?)"; params.append(start)
        if end:
            sql += " AND date(so.request_date)<=date(?)"; params.append(end)
        sql += " ORDER BY datetime(so.request_date) DESC,so.special_order_id DESC;"
        rows=conn.execute(sql,params).fetchall()
        data=[]
        for r in rows:
            d=dict(r)
            d["status_label"]=special.DB_TO_DISPLAY.get(d["status"],str(d["status"]).replace("_"," ").title())
            # Customer email/phone intentionally omitted from report output for privacy minimization.
            data.append(d)
        summary={"orders":len(data),"quantity_requested":sum(int(r["quantity_requested"] or 0) for r in data),
                 "quantity_received":sum(int(r["quantity_received"] or 0) for r in data),
                 "quantity_fulfilled":sum(int(r["quantity_fulfilled"] or 0) for r in data)}
        return True, f"{len(data)} customer special order(s) found.", {"rows":data,"summary":summary}
    except sqlite3.Error:
        logger.exception("Database error creating customer-order report")
        return False, "Could not create the customer-order report.", {"rows": [], "summary": {}}
    finally:
        if conn is not None: conn.close()


def _write_csv(path, headers, rows):
    path=str(path or "").strip()
    if not path: return False,"Choose a CSV file location first.",None
    if not path.lower().endswith(".csv"): path += ".csv"
    try:
        os.makedirs(os.path.dirname(os.path.abspath(path)),exist_ok=True)
        with open(path,"w",newline="",encoding="utf-8") as f:
            w=csv.writer(f); w.writerow(headers); w.writerows(rows)
        return True,f"Report exported to {path}",path
    except OSError:
        logger.exception("Could not export order report")
        return False,"The report could not be written to that location.",None


def export_supplier_order_report(file_path, supplier_id=None, status="all", start_date="", end_date=""):
    ok,msg,report=supplier_order_report(supplier_id,status,start_date,end_date)
    if not ok: return False,msg,None
    rows=[[r["supplier_order_id"],r["supplier_name"],r["order_date"],r["expected_date"],r["received_date"],r["status_label"],r["quantity_ordered"],r["quantity_received"],f"{r['total_cents']/100:.2f}"] for r in report["rows"]]
    return _write_csv(file_path,["Order #","Supplier","Order Date","Expected Date","Received Date","Status","Qty Ordered","Qty Received","Total"],rows)


def export_customer_order_report(file_path, status="all", start_date="", end_date=""):
    ok,msg,report=customer_order_report(status,start_date,end_date)
    if not ok: return False,msg,None
    rows=[[r["special_order_id"],r["customer_name"],r["request_date"],r["needed_by_date"] or "",r["requested_title"],r["requested_author"],r["requested_isbn"],r["quantity_requested"],r["quantity_received"],r["quantity_fulfilled"],r["status_label"]] for r in report["rows"]]
    return _write_csv(file_path,["Order #","Customer","Request Date","Needed By","Book","Author","ISBN","Qty Requested","Qty Received","Qty Fulfilled","Status"],rows)
