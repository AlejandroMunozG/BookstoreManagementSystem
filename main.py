"""
Bookstore Management System
Module: main.py
Author: Alejandro Munoz Garcia (Scrum Master)
Sprint: Sprint 1 (October 6–19, 2026)
Description: Main entry point for the application. Initializes the database,
             manages window navigation, and launches the starter dashboard.
"""

import tkinter as tk
from tkinter import messagebox
import database
import auth_service
from login_gui import loginWindow
import inventory_gui  # Joseph Owens
import book_search_gui  # Adam Toucheque
import supplier_gui  # Adam Toucheque
import supplier_order_gui  # Adam Toucheque
import sales_gui  # S1-T07 Sales Transactions
import special_order_gui  # S2-T02 Customer Special Orders
import inventory_report_gui  # S2-T03 Inventory Reports
import order_report_gui  # S2-T05 Supplier & Customer Order Reports
from ui_widgets import FlatButton  # colored buttons that also render on macOS

# shows start window after successful authentication
def open_dashboard(role):
    dash = tk.Tk()
    dash.title("Bookstore Management System — Main Menu")
    dash.geometry("600x610")
    dash.configure(bg="#f4f6f9")

    # Idle session check runs even when no feature buttons are pressed.
    def check_session():
        if not dash.winfo_exists():
            return
        if not auth_service.session_is_active(touch=False):
            messagebox.showwarning("Session expired", "Your session expired due to inactivity. Please sign in again.")
            dash.destroy()
            start_app()
            return
        dash.after(1000, check_session)

    def guarded(action):
        def run():
            if not auth_service.session_is_active():
                messagebox.showwarning("Session expired", "Please sign in again.")
                dash.destroy()
                start_app()
                return
            action(dash)
        return run

    dash.after(1000, check_session)

    # header card
    header = tk.Frame(dash, bg="#2b6cb0", padx=20, pady=15)
    header.pack(fill="x")

    user_info = auth_service.get_current_user()
    tk.Label(
        header, text="Bookstore Management System", font=("Helvetica", 14, "bold"),
        bg="#2b6cb0", fg="white"
    ).pack(anchor="w")

    tk.Label(
        header, text=f"User: {user_info['username']}  |  Role: {role.upper()}", font=("Helvetica", 10),
        bg="#2b6cb0", fg="#bee3f8"
    ).pack(anchor="w", pady=(2, 0))

    # module placeholder body
    body = tk.Frame(dash, bg="white", padx=20, pady=20, relief="ridge", bd=1)
    body.pack(expand=True, fill="both", padx=20, pady=15)

    tk.Label(
        body, text="Bookstore Management Modules", font=("Helvetica", 11, "bold"),
        bg="white", fg="#2d3748"
    ).pack(anchor="w", pady=(0, 10))

    # button for the other parts
    btn_style = {"font": ("Helvetica", 10), "bg": "#edf2f7", "fg": "#2d3748", "relief": "groove", "bd": 1, "pady": 6}

    FlatButton(body, text="📦 Inventory Management", command=guarded(inventory_gui.open_inventory),
              **btn_style).pack(fill="x", pady=3)
    FlatButton(body, text="🔍 Book Search", command=guarded(book_search_gui.open_book_search), **btn_style).pack(fill="x", pady=3)
    FlatButton(body, text="🛒 Sales Transactions", command=guarded(sales_gui.open_sales), **btn_style).pack(fill="x", pady=3)
    FlatButton(body, text="🏢 Supplier Management", command=guarded(supplier_gui.open_suppliers), **btn_style).pack(fill="x", pady=3)
    FlatButton(body, text="🚚 Supplier Orders", command=guarded(supplier_order_gui.open_supplier_orders), **btn_style).pack(fill="x", pady=3)

    FlatButton(body, text="📋 Customer Special Orders", command=guarded(special_order_gui.open_special_orders), **btn_style).pack(fill="x", pady=3)
    FlatButton(body, text="📊 Inventory Reports", command=guarded(inventory_report_gui.open_inventory_reports), **btn_style).pack(fill="x", pady=3)
    FlatButton(body, text="📑 Supplier & Customer Order Reports", command=guarded(order_report_gui.open_order_reports), **btn_style).pack(fill="x", pady=3)

    # logout button
    def handle_logout():
        dash.destroy()
        auth_service.logout()
        start_app()

    FlatButton(
        body, text="Log Out", font=("Helvetica", 9),
        bg="#e53e3e", fg="#ffffff",
        command=handle_logout
    ).pack(fill="x", pady=(5, 0))

    dash.protocol("WM_DELETE_WINDOW", lambda: (auth_service.logout(), dash.destroy()))
    dash.mainloop()

# starts from login part
def start_app():
    login_root = tk.Tk()
    loginWindow(login_root, on_login_success=open_dashboard)
    login_root.mainloop()


if __name__ == "__main__":
    # initialize SQLite database & seed default user
    try:
        database.initialize_db()
    except Exception as exc:  # show the problem instead of failing silently in a packaged app
        err_root = tk.Tk()
        err_root.withdraw()
        messagebox.showerror("Bookstore Management System",
                             f"The database could not be opened.\n\n{exc}")
        err_root.destroy()
        raise SystemExit(1)

    # launch application
    start_app()
