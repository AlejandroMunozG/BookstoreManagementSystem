"""
Bookstore Management System
Module: login_gui.py
Author: Alejandro Munoz Garcia (Scrum Master)
Sprint: Sprint 1 (October 6–19, 2026)
Description: Tkinter graphical interface for user authentication,
             credential submission, and session initiation.
"""

import tkinter as tk
from tkinter import messagebox
import auth_service
from ui_widgets import FlatButton, entry_colors

class loginWindow:
    def __init__(self, root, on_login_success=None):
        self.root = root
        self.on_login_success = on_login_success

        # window config
        self.root.title("Bookstore Management System - Sign In")
        # window size is set after the widgets are built (see end of __init__) so it
        # always fits its contents; a fixed 400x320 cut off the Sign In button on macOS
        self.root.resizable(False,False) # if you can resize the window x,y
        self.root.configure(bg="#f4f6f9") # change color of background

        # card container frame
        card = tk.Frame(root, bg="White", padx=25, pady=25, relief="ridge",bd=1)
        card.pack(expand=True, fill="both", padx=20, pady=20)

        # Header Title
        title_label = tk.Label(
            card, text="Bookstore System", font=("Helvetica",16,"bold"), bg="white",fg="#1a202c"
        )
        title_label.pack(pady=(0,4))

        subtitle_label = tk.Label(
            card, text="Enter your credentials to continue", font=("Helvetica", 9),
            bg="white", fg="#718096"
        )
        subtitle_label.pack(pady=(0, 15))

        # username input entry
        tk.Label(card, text="Username", font=("Helvetica",10,"bold"),bg="white", fg="#2d3748", anchor="w").pack(fill="x")
        self.username_entry = tk.Entry(card, font=("Helvetica",11), relief="solid", bd=1, **entry_colors())
        self.username_entry.pack(fill="x", ipady=4, pady=(2, 10))
        self.username_entry.focus()

        # password input entry w/ masked password *
        tk.Label(card, text="Password", font=("Helvetica", 10, "bold"), bg="white", fg="#2d3748", anchor="w").pack(
            fill="x")
        self.password_entry = tk.Entry(card, font=("Helvetica", 11), show="*", relief="solid", bd=1, **entry_colors())
        self.password_entry.pack(fill="x", ipady=4, pady=(2, 15))

        # submit btn
        # FlatButton instead of tk.Button: macOS ignores tk.Button colors (white text vanished)
        self.login_btn = FlatButton(
            card, text="Sign In", font=("Helvetica", 11, "bold"),
            bg="#2b6cb0", fg="white", activebackground="#2c5282", activeforeground="white",
            command=self.handle_login
        )
        self.login_btn.pack(fill="x", ipady=6)

        # binds enter key to work as pressing submuit button
        self.root.bind("<Return>", lambda event: self.handle_login())

        # size the window to fit everything (at least 400 px wide)
        self.root.update_idletasks()
        width = max(400, self.root.winfo_reqwidth())
        height = self.root.winfo_reqheight()
        self.root.geometry(f"{width}x{height}")

    # reads input and asks auth_service to verify creds
    def handle_login(self):
        user = self.username_entry.get()
        pwd = self.password_entry.get()

        success, role, message = auth_service.authenticate(user, pwd)

        if success:
            messagebox.showinfo("Sign In Successful", f"Welcome back, {user}!\nLogged in as: {role.upper()}")
            self.root.destroy()  # Closes login window

            if self.on_login_success:
                self.on_login_success(role)
        else:
            messagebox.showerror("Sign In Failed", message)
            self.password_entry.delete(0, tk.END)
            self.password_entry.focus()

# checks script
if __name__ == "__main__":
    def dummy_dashboard(role):
        print(f"--> Successfully navigated to Dashboard with role: {role}")

    app_root = tk.Tk()
    loginWindow(app_root, on_login_success=dummy_dashboard)
    app_root.mainloop()