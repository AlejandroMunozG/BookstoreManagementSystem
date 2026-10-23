"""
Bookstore Management System
Module: supplier_gui.py
Author: Adam Toucheque (Development Team)
Sprint: Sprint 1 (October 6-19, 2026)
Task: S1-T08 - Supplier management interface (EP-07)

Tkinter interface for viewing, adding, editing, deactivating/reactivating,
and reviewing supplier change history. Authorization is enforced in both
this interface and supplier_service.py.
"""

import json
import tkinter as tk
from tkinter import ttk, messagebox

import auth_service
import supplier_service as suppliers

BG = "#f4f6f9"
CARD = "white"
PRIMARY = "#2b6cb0"
PRIMARY_DARK = "#2c5282"
TEXT = "#2d3748"
MUTED = "#718096"
DANGER = "#e53e3e"
SUCCESS = "#2f855a"
FONT = "Helvetica"


class SupplierWindow:
    def __init__(self, root):
        self.root = root
        self.selected_id = None
        self.selected_active = True
        self.can_manage = suppliers.can_manage_suppliers()

        root.title("Bookstore Management System - Supplier Management")
        root.geometry("1040x650")
        root.minsize(920, 600)
        root.configure(bg=BG)

        self._style()
        self._build_header()
        self._build_status_bar()
        self._build_body()
        self.clear_form()
        self.refresh()

    def _style(self):
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(
            "Treeview", font=(FONT, 10), rowheight=26,
            background=CARD, fieldbackground=CARD, foreground=TEXT,
        )
        style.configure(
            "Treeview.Heading", font=(FONT, 10, "bold"),
            background="#edf2f7", foreground=TEXT, relief="flat",
        )
        style.map(
            "Treeview",
            background=[("selected", "#bee3f8")],
            foreground=[("selected", TEXT)],
        )

    def _build_header(self):
        header = tk.Frame(self.root, bg=PRIMARY, padx=20, pady=12)
        header.pack(fill="x")
        tk.Label(
            header, text="Supplier Management", font=(FONT, 14, "bold"),
            bg=PRIMARY, fg="white",
        ).pack(side="left")
        user = auth_service.get_current_user() or {}
        role = user.get("role") or "-"
        who = f"User: {user.get('username') or '-'}  |  Role: {str(role).upper()}"
        tk.Label(
            header, text=who, font=(FONT, 10), bg=PRIMARY, fg="#bee3f8",
        ).pack(side="right")

    def _build_status_bar(self):
        self.status = tk.Label(
            self.root, text="", font=(FONT, 10), bg="#edf2f7", fg=TEXT,
            anchor="w", padx=16, pady=6,
        )
        self.status.pack(fill="x", side="bottom")

    def _build_body(self):
        body = tk.Frame(self.root, bg=BG)
        body.pack(fill="both", expand=True, padx=16, pady=12)
        body.columnconfigure(0, weight=3)
        body.columnconfigure(1, weight=2, minsize=350)
        body.rowconfigure(0, weight=1)

        self._build_list_panel(body)
        self._build_form_panel(body)

    def _card(self, parent):
        return tk.Frame(parent, bg=CARD, padx=14, pady=12, relief="ridge", bd=1)

    def _build_list_panel(self, parent):
        card = self._card(parent)
        card.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        card.rowconfigure(1, weight=1)
        card.columnconfigure(0, weight=1)

        bar = tk.Frame(card, bg=CARD)
        bar.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        tk.Label(
            bar, text="Filter", font=(FONT, 10, "bold"), bg=CARD, fg=TEXT,
        ).pack(side="left")
        self.filter_var = tk.StringVar()
        self.filter_var.trace_add("write", lambda *_: self.refresh())
        tk.Entry(
            bar, textvariable=self.filter_var, font=(FONT, 11),
            relief="solid", bd=1, width=28,
        ).pack(side="left", padx=8, ipady=3)
        self.show_inactive = tk.BooleanVar(value=False)
        tk.Checkbutton(
            bar, text="Show inactive", variable=self.show_inactive,
            bg=CARD, fg=TEXT, activebackground=CARD, command=self.refresh,
        ).pack(side="left")

        cols = ("name", "email", "phone", "status")
        heads = ("Supplier", "Email", "Phone", "Status")
        widths = (190, 205, 125, 80)
        tree_frame = tk.Frame(card, bg=CARD)
        tree_frame.grid(row=1, column=0, sticky="nsew")
        tree_frame.rowconfigure(0, weight=1)
        tree_frame.columnconfigure(0, weight=1)
        self.tree = ttk.Treeview(
            tree_frame, columns=cols, show="headings", selectmode="browse"
        )
        for col, head, width in zip(cols, heads, widths):
            self.tree.heading(col, text=head)
            self.tree.column(col, width=width, anchor="w", stretch=col in ("name", "email"))
        self.tree.tag_configure("inactive", foreground="#a0aec0")
        scroll = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        self.tree.bind("<<TreeviewSelect>>", self.on_select)

        self.count_label = tk.Label(
            card, text="", font=(FONT, 9), bg=CARD, fg=MUTED, anchor="w"
        )
        self.count_label.grid(row=2, column=0, sticky="ew", pady=(6, 0))

    def _labeled_entry(self, parent, row, label):
        tk.Label(
            parent, text=label, font=(FONT, 10, "bold"), bg=CARD, fg=TEXT,
            anchor="w",
        ).grid(row=row, column=0, sticky="w", pady=4)
        entry = tk.Entry(
            parent, font=(FONT, 11), relief="solid", bd=1,
            disabledbackground="#edf2f7", disabledforeground=MUTED,
        )
        entry.grid(row=row, column=1, sticky="ew", pady=4, ipady=3)
        return entry

    def _button(self, parent, text, command, bg=PRIMARY, fg="white"):
        return tk.Button(
            parent, text=text, command=command, font=(FONT, 10, "bold"),
            bg=bg, fg=fg, activebackground=PRIMARY_DARK,
            activeforeground="white", relief="flat", cursor="hand2",
            padx=10, pady=4,
        )

    def _build_form_panel(self, parent):
        card = self._card(parent)
        card.grid(row=0, column=1, sticky="nsew")
        card.columnconfigure(1, weight=1)

        self.form_title = tk.Label(
            card, text="", font=(FONT, 12, "bold"), bg=CARD, fg=TEXT
        )
        self.form_title.grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))

        self.name_entry = self._labeled_entry(card, 1, "Supplier name")
        self.email_entry = self._labeled_entry(card, 2, "Email")
        self.phone_entry = self._labeled_entry(card, 3, "Phone")

        tk.Label(
            card, text="Status", font=(FONT, 10, "bold"), bg=CARD, fg=TEXT,
        ).grid(row=4, column=0, sticky="w", pady=4)
        self.active_label = tk.Label(
            card, text="Active", font=(FONT, 10, "bold"), bg=CARD, fg=SUCCESS
        )
        self.active_label.grid(row=4, column=1, sticky="w", pady=4)

        btns = tk.Frame(card, bg=CARD)
        btns.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(8, 4))
        self.new_btn = self._button(btns, "New", self.clear_form, bg="#edf2f7", fg=TEXT)
        self.new_btn.pack(side="left")
        self.save_btn = self._button(btns, "Add supplier", self.save)
        self.save_btn.pack(side="left", padx=6)
        self.active_btn = self._button(btns, "Deactivate", self.toggle_active, bg=DANGER)
        self.active_btn.pack(side="right")

        ttk.Separator(card).grid(row=6, column=0, columnspan=2, sticky="ew", pady=12)
        tk.Label(
            card, text="Recent Changes", font=(FONT, 11, "bold"), bg=CARD, fg=TEXT
        ).grid(row=7, column=0, columnspan=2, sticky="w")
        self.history = tk.Listbox(
            card, height=10, font=(FONT, 9), relief="flat", bg="#f7fafc",
            fg=TEXT, highlightthickness=0,
        )
        self.history.grid(row=8, column=0, columnspan=2, sticky="nsew", pady=(5, 0))
        card.rowconfigure(8, weight=1)

        if not self.can_manage:
            tk.Label(
                card,
                text="View-only access: supplier changes require the owner role.",
                font=(FONT, 9), bg=CARD, fg=MUTED, wraplength=320, justify="left",
            ).grid(row=9, column=0, columnspan=2, sticky="w", pady=(10, 0))
            self.new_btn.configure(state="disabled")
            self.save_btn.configure(state="disabled")
            self.active_btn.configure(state="disabled")

    def _set_entry(self, entry, value):
        original = str(entry.cget("state"))
        if original == "disabled":
            entry.configure(state="normal")
        entry.delete(0, tk.END)
        entry.insert(0, value or "")
        if original == "disabled":
            entry.configure(state="disabled")

    def _set_form_editable(self, editable):
        state = "normal" if editable and self.can_manage else "disabled"
        for entry in (self.name_entry, self.email_entry, self.phone_entry):
            entry.configure(state=state)
        if self.can_manage:
            self.save_btn.configure(state="normal")
            self.active_btn.configure(state="normal" if self.selected_id else "disabled")

    def clear_form(self):
        self.selected_id = None
        self.selected_active = True
        for entry in (self.name_entry, self.email_entry, self.phone_entry):
            self._set_entry(entry, "")
        self.form_title.configure(text="New Supplier" if self.can_manage else "Supplier Details")
        self.active_label.configure(text="Active", fg=SUCCESS)
        self.history.delete(0, tk.END)
        if self.can_manage:
            self.save_btn.configure(text="Add supplier")
            self.active_btn.configure(text="Deactivate", bg=DANGER, state="disabled")
        self._set_form_editable(self.can_manage)
        for item in self.tree.selection():
            self.tree.selection_remove(item)

    def refresh(self):
        ok, msg, rows = suppliers.list_suppliers(
            self.filter_var.get(), self.show_inactive.get()
        )
        if not ok:
            self._status(msg, error=True)
            return
        selected = self.selected_id
        for item in self.tree.get_children():
            self.tree.delete(item)
        selected_item = None
        for row in rows:
            iid = str(row["supplier_id"])
            tags = ("inactive",) if not row["active"] else ()
            self.tree.insert(
                "", "end", iid=iid,
                values=(
                    row["supplier_name"], row.get("email") or "",
                    row.get("phone") or "", row["status"],
                ),
                tags=tags,
            )
            if row["supplier_id"] == selected:
                selected_item = iid
        self.count_label.configure(text=msg)
        if selected_item:
            self.tree.selection_set(selected_item)
            self.tree.see(selected_item)

    def on_select(self, _event=None):
        selection = self.tree.selection()
        if not selection:
            return
        supplier_id = int(selection[0])
        ok, msg, row = suppliers.get_supplier(supplier_id)
        if not ok:
            self._status(msg, error=True)
            return
        self.selected_id = supplier_id
        self.selected_active = row["active"]
        self.form_title.configure(text="Supplier Details")
        self._set_entry(self.name_entry, row["supplier_name"])
        self._set_entry(self.email_entry, row.get("email") or "")
        self._set_entry(self.phone_entry, row.get("phone") or "")
        self.active_label.configure(
            text=row["status"], fg=SUCCESS if row["active"] else MUTED
        )
        if self.can_manage:
            self.save_btn.configure(text="Save changes", state="normal")
            if row["active"]:
                self.active_btn.configure(text="Deactivate", bg=DANGER, state="normal")
            else:
                self.active_btn.configure(text="Reactivate", bg=SUCCESS, state="normal")
        self._set_form_editable(self.can_manage)
        self.refresh_history()
        self._status(msg)

    def save(self):
        if not self.can_manage:
            self._status("You do not have permission to change suppliers.", error=True)
            return
        name = self.name_entry.get()
        email = self.email_entry.get()
        phone = self.phone_entry.get()
        if self.selected_id is None:
            ok, msg, supplier_id = suppliers.add_supplier(name, email, phone)
        else:
            ok, msg, supplier_id = suppliers.update_supplier(
                self.selected_id, name, email, phone
            )
        if not ok:
            self._status(msg, error=True)
            messagebox.showerror("Supplier", msg, parent=self.root)
            return
        self.selected_id = supplier_id
        self.refresh()
        self._select_id(supplier_id)
        self._status(msg, success=True)

    def toggle_active(self):
        if self.selected_id is None:
            self._status("Please select a supplier first.", error=True)
            return
        if not self.can_manage:
            self._status("You do not have permission to change suppliers.", error=True)
            return
        action = "reactivate" if not self.selected_active else "deactivate"
        if not messagebox.askyesno(
            "Confirm Supplier Change",
            f"Are you sure you want to {action} this supplier?",
            parent=self.root,
        ):
            return
        if self.selected_active:
            ok, msg, _ = suppliers.deactivate_supplier(self.selected_id)
        else:
            ok, msg, _ = suppliers.reactivate_supplier(self.selected_id)
        if not ok:
            self._status(msg, error=True)
            messagebox.showerror("Supplier", msg, parent=self.root)
            return
        self.show_inactive.set(True)
        self.refresh()
        self._select_id(self.selected_id)
        self._status(msg, success=True)

    def refresh_history(self):
        self.history.delete(0, tk.END)
        if self.selected_id is None:
            return
        ok, msg, rows = suppliers.get_change_history(self.selected_id, limit=12)
        if not ok:
            self.history.insert(tk.END, msg)
            return
        if not rows:
            self.history.insert(tk.END, "No recorded changes yet.")
            return
        for row in rows:
            who = row.get("username") or (
                f"user #{row.get('changed_by')}" if row.get("changed_by") else "system"
            )
            details = self._history_summary(row)
            self.history.insert(
                tk.END,
                f"{row.get('changed_at', '')}  {row.get('action', '')} by {who}{details}",
            )

    def _history_summary(self, row):
        try:
            old = json.loads(row.get("old_data") or "{}")
            new = json.loads(row.get("new_data") or "{}")
        except (TypeError, json.JSONDecodeError):
            return ""
        if not old and new:
            return f" - added {new.get('supplier_name', '')}"
        changes = []
        for field, label in (
            ("supplier_name", "name"),
            ("contact_email", "email"),
            ("phone", "phone"),
            ("active", "status"),
        ):
            if old.get(field) != new.get(field):
                changes.append(label)
        return f" - changed {', '.join(changes)}" if changes else ""

    def _select_id(self, supplier_id):
        iid = str(supplier_id)
        if self.tree.exists(iid):
            self.tree.selection_set(iid)
            self.tree.focus(iid)
            self.tree.see(iid)
            self.on_select()

    def _status(self, message, error=False, success=False):
        color = DANGER if error else SUCCESS if success else TEXT
        self.status.configure(text=message, fg=color)


def open_suppliers(parent=None):
    """Open supplier management as a child of the main dashboard."""
    if parent is not None:
        win = tk.Toplevel(parent)
    else:
        win = tk.Tk()
    SupplierWindow(win)
    if parent is None:
        win.mainloop()
    return win


if __name__ == "__main__":
    root = tk.Tk()
    SupplierWindow(root)
    root.mainloop()
