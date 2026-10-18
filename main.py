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

# shows start window after successful authentication
def open_dashboard(role):
    dash = tk.Tk()
    dash.title("Bookstore Management System — Main Menu")
    dash.geometry("520x360")
    dash.configure(bg="#f4f6f9")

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
        body, text="Active Modules (Sprint 1)", font=("Helvetica", 11, "bold"),
        bg="white", fg="#2d3748"
    ).pack(anchor="w", pady=(0, 10))

    # button for the other parts
    btn_style = {"font": ("Helvetica", 10), "bg": "#edf2f7", "fg": "#2d3748", "relief": "groove"}

    tk.Button(body, text="📦 Inventory Management (Package C - In Progress)", **btn_style).pack(fill="x", pady=3)
    tk.Button(body, text="🔍 Book Search & Sales (Package D - In Progress)", **btn_style).pack(fill="x", pady=3)
    tk.Button(body, text="🚚 Supplier Orders (Package E - In Progress)", **btn_style).pack(fill="x", pady=3)

    # logout button
    def handle_logout():
        dash.destroy()
        auth_service.logout()
        start_app()

    tk.Button(
        body, text="Exit Application", font=("Helvetica", 9),
        bg="#e53e3e", fg="#ffffff", relief="flat", cursor="hand2",
        command=dash.destroy
    ).pack(fill="x", pady=(5, 0))

    dash.mainloop()

# starts from login part
def start_app():
    login_root = tk.Tk()
    loginWindow(login_root, on_login_success=open_dashboard)
    login_root.mainloop()


if __name__ == "__main__":
    # initialize SQLite database & seed default user
    database.initialize_db()

    # launch application
    start_app()
