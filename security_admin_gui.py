"""
Bookstore Management System
Module: main.py
Author: Alejandro Munoz Garcia (Scrum Master)
Sprint: Sprint 1 & Sprint 2 (October 6–November 2, 2026)
Description: Main entry point for the application. Initializes the database,
             enforces UI and server-side RBAC gating (S2-T01), manages window
             navigation, and launches the dashboard.
"""

import tkinter as tk
from tkinter import messagebox
import database
import auth_service
from login_gui import loginWindow
import inventory_gui  # Joseph Owens (S1-T04/T05)
import book_search_gui  # Adam Toucheque (S1-T06)
import supplier_gui  # Adam Toucheque (S1-T08)
import supplier_order_gui  # Adam Toucheque (S1-T09)
import sales_gui  # S1-T07 Sales Transactions
import special_order_gui  # S2-T02 Customer Special Orders
try:
    import inventory_report_gui  # S2-T03 Inventory Reports
except ImportError:
    inventory_report_gui = None
import order_report_gui  # S2-T05 Supplier & Customer Order Reports
import security_admin_gui  # Alejandro Munoz Garcia (S2-T01, S2-T06, S2-T07)
from ui_widgets import FlatButton  # colored buttons that also render on macOS


def open_dashboard(role):
    dash = tk.Tk()
    dash.title("Bookstore Management System — Main Menu")
    dash.geometry("620x680")
    dash.configure(bg="#f4f6f9")

    role_clean = str(role or "").lower()
    is_owner = role_clean == "owner"

    # Idle session check runs even when no feature buttons are pressed.
    def check_session():
        if not dash.winfo_exists():
            return
        if not auth_service.session_is_active(touch=False):
            messagebox.showwarning(
                "Session expired",
                "Your session expired due to inactivity. Please sign in again.",
            )
            dash.destroy()
            start_app()
            return
        dash.after(1000, check_session)

    def guarded(action, permission_code=None):
        def run():
            if not auth_service.session_is_active():
                messagebox.showwarning("Session expired", "Please sign in again.")
                dash.destroy()
                start_app()
                return
            if permission_code:
                ok, err_msg = auth_service.authorize_action(permission_code)
                if not ok:
                    messagebox.showerror("Access Denied", err_msg, parent=dash)
                    return
            if action is not None:
                action(dash)
        return run

    dash.after(1000, check_session)

    # Header card
    header = tk.Frame(dash, bg="#2b6cb0", padx=20, pady=15)
    header.pack(fill="x")

    user_info = auth_service.get_current_user()
    tk.Label(
        header, text="Bookstore Management System", font=("Helvetica", 14, "bold"),
        bg="#2b6cb0", fg="white"
    ).pack(anchor="w")

    tk.Label(
        header,
        text=f"User: {user_info['username']}  |  Role: {role_clean.upper()}",
        font=("Helvetica", 10),
        bg="#2b6cb0",
        fg="#bee3f8",
    ).pack(anchor="w", pady=(2, 0))

    # Module buttons body
    body = tk.Frame(dash, bg="white", padx=20, pady=20, relief="ridge", bd=1)
    body.pack(expand=True, fill="both", padx=20, pady=15)

    tk.Label(
        body, text="Bookstore Management Modules", font=("Helvetica", 11, "bold"),
        bg="white", fg="#2d3748"
    ).pack(anchor="w", pady=(0, 10))

    btn_style = {
        "font": ("Helvetica", 10),
        "bg": "#edf2f7",
        "fg": "#2d3748",
        "relief": "groove",
        "bd": 1,
        "pady": 6,
    }
    owner_state = "normal" if is_owner else "disabled"

    # Operational modules (accessible to Owner and Staff)
    FlatButton(
        body,
        text="📦 Inventory Management",
        command=guarded(inventory_gui.open_inventory, "inventory.view"),
        **btn_style,
    ).pack(fill="x", pady=3)
    FlatButton(
        body,
        text="🔍 Book Search",
        command=guarded(book_search_gui.open_book_search, "catalog.search"),
        **btn_style,
    ).pack(fill="x", pady=3)
    FlatButton(
        body,
        text="🛒 Sales Transactions",
        command=guarded(sales_gui.open_sales, "sales.process"),
        **btn_style,
    ).pack(fill="x", pady=3)
    FlatButton(
        body,
        text="🏢 Supplier Management",
        command=guarded(supplier_gui.open_suppliers, "suppliers.view"),
        **btn_style,
    ).pack(fill="x", pady=3)
    FlatButton(
        body,
        text="🚚 Supplier Orders",
        command=guarded(supplier_order_gui.open_supplier_orders, "supplier_orders.view"),
        **btn_style,
    ).pack(fill="x", pady=3)
    FlatButton(
        body,
        text="📋 Customer Special Orders",
        command=guarded(special_order_gui.open_special_orders, "special_orders.use"),
        **btn_style,
    ).pack(fill="x", pady=3)

    # Owner-only reporting and security administration modules (UI-gated & server-gated per S2-T01)
    inv_rep_action = getattr(inventory_report_gui, "open_inventory_reports", None)
    FlatButton(
        body,
        text="📊 Inventory Reports (Owner Only)",
        command=guarded(inv_rep_action, "reports.inventory"),
        state=owner_state,
        **btn_style,
    ).pack(fill="x", pady=3)
    FlatButton(
        body,
        text="📑 Supplier & Customer Order Reports (Owner Only)",
        command=guarded(order_report_gui.open_order_reports, "reports.orders"),
        state=owner_state,
        **btn_style,
    ).pack(fill="x", pady=3)
    FlatButton(
        body,
        text="🔐 Security, Roles, Audit Logs & Backups (Owner Only)",
        command=guarded(security_admin_gui.open_security_admin, "users.manage"),
        state=owner_state,
        **btn_style,
    ).pack(fill="x", pady=3)

    if not is_owner:
        tk.Label(
            body,
            text="Note: Owner-only reports and security settings are disabled for Staff accounts.",
            font=("Helvetica", 8),
            bg="white",
            fg="#718096",
        ).pack(anchor="w", pady=(4, 0))

    # Logout button
    def handle_logout():
        dash.destroy()
        auth_service.logout()
        start_app()

    FlatButton(
        body, text="Log Out", font=("Helvetica", 9, "bold"),
        bg="#e53e3e", fg="#ffffff",
        command=handle_logout
    ).pack(fill="x", pady=(10, 0))

    dash.protocol("WM_DELETE_WINDOW", lambda: (auth_service.logout(), dash.destroy()))
    dash.mainloop()


def start_app():
    login_root = tk.Tk()
    loginWindow(login_root, on_login_success=open_dashboard)
    login_root.mainloop()


if __name__ == "__main__":
    try:
        database.initialize_db()
    except Exception as exc:
        err_root = tk.Tk()
        err_root.withdraw()
        messagebox.showerror(
            "Bookstore Management System",
            f"The database could not be opened.\n\n{exc}",
        )
        err_root.destroy()
        raise SystemExit(1)

    start_app()