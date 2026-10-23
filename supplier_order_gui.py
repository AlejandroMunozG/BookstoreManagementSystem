"""
Bookstore Management System
Module: supplier_order_gui.py
Author: Adam Toucheque (Development Team)
Sprint: Sprint 1 (October 6-19, 2026)
Task: S1-T09 - Supplier order creation and tracking

Tkinter interface for creating supplier purchase orders, tracking status,
viewing line items, and receiving stock into inventory.
"""

from __future__ import annotations

from datetime import date, timedelta
import tkinter as tk
from tkinter import ttk, messagebox

import auth_service
import supplier_order_service as orders

BG = "#f4f6f9"
CARD = "white"
TEXT = "#2d3748"
MUTED = "#718096"
PRIMARY = "#2b6cb0"
PRIMARY_DARK = "#2c5282"
SUCCESS = "#2f855a"
WARNING = "#b7791f"
DANGER = "#c53030"
FONT = "Helvetica"


def _session_role():
    return str((auth_service.get_current_user() or {}).get("role") or "").lower()


def open_supplier_orders(parent=None):
    return SupplierOrderWindow(parent)


class SupplierOrderWindow:
    def __init__(self, parent=None):
        self.parent = parent
        self.root = tk.Toplevel(parent) if parent is not None else tk.Tk()
        self.root.title("Bookstore Management System — Supplier Orders")
        self.root.geometry("1080x680")
        self.root.minsize(950, 610)
        self.root.configure(bg=BG)
        self.selected_id = None
        self.can_manage = _session_role() == "owner"

        self._build_header()
        self._build_body()
        self._build_status()
        self.refresh()
        self.clear_details()

    def _build_header(self):
        header = tk.Frame(self.root, bg=PRIMARY, padx=20, pady=13)
        header.pack(fill="x")
        tk.Label(
            header, text="Supplier Orders", font=(FONT, 15, "bold"),
            bg=PRIMARY, fg="white"
        ).pack(side="left")
        user = auth_service.get_current_user() or {}
        tk.Label(
            header,
            text=f"{user.get('username') or 'User'}  |  {(_session_role() or 'unknown').upper()}",
            font=(FONT, 9), bg=PRIMARY, fg="#bee3f8"
        ).pack(side="right")

    def _card(self, parent):
        return tk.Frame(parent, bg=CARD, padx=14, pady=14, relief="ridge", bd=1)

    def _button(self, parent, text, command, bg=PRIMARY, fg="white"):
        return tk.Button(
            parent, text=text, command=command, font=(FONT, 9, "bold"),
            bg=bg, fg=fg, activebackground=PRIMARY_DARK,
            activeforeground="white", relief="flat", cursor="hand2", padx=9, pady=5
        )

    def _build_body(self):
        body = tk.Frame(self.root, bg=BG, padx=16, pady=12)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=4)
        body.columnconfigure(1, weight=5)
        body.rowconfigure(0, weight=1)

        # Order list panel
        left = self._card(body)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 7))
        left.columnconfigure(0, weight=1)
        left.rowconfigure(2, weight=1)

        top = tk.Frame(left, bg=CARD)
        top.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        top.columnconfigure(1, weight=1)
        tk.Label(top, text="Find", font=(FONT, 9, "bold"), bg=CARD, fg=TEXT).grid(row=0, column=0, padx=(0, 6))
        self.filter_var = tk.StringVar()
        ent = tk.Entry(top, textvariable=self.filter_var, font=(FONT, 10), relief="solid", bd=1)
        ent.grid(row=0, column=1, sticky="ew", ipady=3)
        ent.bind("<Return>", lambda _e: self.refresh())
        tk.Label(top, text="Status", font=(FONT, 9, "bold"), bg=CARD, fg=TEXT).grid(row=0, column=2, padx=(10, 5))
        self.status_var = tk.StringVar(value="all")
        self.status_combo = ttk.Combobox(top, textvariable=self.status_var, state="readonly", width=18)
        self.status_combo.grid(row=0, column=3)
        self.status_combo.bind("<<ComboboxSelected>>", lambda _e: self.refresh())
        self._button(top, "Refresh", self.refresh, bg="#4a5568").grid(row=0, column=4, padx=(6, 0))

        btnrow = tk.Frame(left, bg=CARD)
        btnrow.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        self.new_btn = self._button(btnrow, "New Supplier Order", self.open_new_order)
        self.new_btn.pack(side="left")
        if not self.can_manage:
            self.new_btn.configure(state="disabled")
            tk.Label(
                btnrow, text="Staff access is view-only for supplier orders.",
                font=(FONT, 8), bg=CARD, fg=MUTED
            ).pack(side="left", padx=8)

        cols = ("id", "supplier", "status", "ordered", "expected", "total")
        heads = ("#", "Supplier", "Status", "Order Date", "Expected", "Total")
        widths = (45, 165, 120, 90, 90, 80)
        tf = tk.Frame(left, bg=CARD)
        tf.grid(row=2, column=0, sticky="nsew")
        tf.columnconfigure(0, weight=1)
        tf.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(tf, columns=cols, show="headings", selectmode="browse")
        for c, h, w in zip(cols, heads, widths):
            self.tree.heading(c, text=h)
            self.tree.column(c, width=w, anchor="w", stretch=c in ("supplier",))
        scr = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scr.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scr.grid(row=0, column=1, sticky="ns")
        self.tree.bind("<<TreeviewSelect>>", self.on_select)
        self.count_label = tk.Label(left, text="", font=(FONT, 9), bg=CARD, fg=MUTED, anchor="w")
        self.count_label.grid(row=3, column=0, sticky="ew", pady=(6, 0))

        # Detail panel
        right = self._card(body)
        right.grid(row=0, column=1, sticky="nsew", padx=(7, 0))
        right.columnconfigure(1, weight=1)
        right.rowconfigure(7, weight=1)

        tk.Label(right, text="Order Details", font=(FONT, 12, "bold"), bg=CARD, fg=TEXT).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 8)
        )
        self.detail_vars = {}
        fields = [
            ("Order", "order"), ("Supplier", "supplier"), ("Status", "status"),
            ("Order date", "order_date"), ("Expected", "expected"), ("Received", "received"),
        ]
        row = 1
        for label, key in fields:
            tk.Label(right, text=label, font=(FONT, 9, "bold"), bg=CARD, fg=TEXT).grid(row=row, column=0, sticky="nw", pady=2)
            var = tk.StringVar(value="—")
            self.detail_vars[key] = var
            tk.Label(right, textvariable=var, font=(FONT, 9), bg=CARD, fg=TEXT, anchor="w").grid(row=row, column=1, sticky="ew", pady=2)
            row += 1

        lines_frame = tk.Frame(right, bg=CARD)
        lines_frame.grid(row=7, column=0, columnspan=2, sticky="nsew", pady=(8, 6))
        lines_frame.rowconfigure(1, weight=1)
        lines_frame.columnconfigure(0, weight=1)
        tk.Label(lines_frame, text="Books on Order", font=(FONT, 10, "bold"), bg=CARD, fg=TEXT).grid(row=0, column=0, sticky="w")
        lcols = ("title", "qty", "received", "remaining", "cost", "total")
        lheads = ("Book", "Ordered", "Received", "Remaining", "Unit Cost", "Line Total")
        lwidths = (220, 65, 65, 70, 75, 85)
        self.line_tree = ttk.Treeview(lines_frame, columns=lcols, show="headings", height=9)
        for c, h, w in zip(lcols, lheads, lwidths):
            self.line_tree.heading(c, text=h)
            # Keep readable column widths. The horizontal scrollbar below lets
            # users reach every column when the window is narrowed.
            self.line_tree.column(c, width=w, anchor="w", stretch=False)
        ls = ttk.Scrollbar(lines_frame, orient="vertical", command=self.line_tree.yview)
        lhs = ttk.Scrollbar(lines_frame, orient="horizontal", command=self.line_tree.xview)
        self.line_tree.configure(yscrollcommand=ls.set, xscrollcommand=lhs.set)
        self.line_tree.grid(row=1, column=0, sticky="nsew", pady=(5, 0))
        ls.grid(row=1, column=1, sticky="ns", pady=(5, 0))
        lhs.grid(row=2, column=0, sticky="ew")

        self.total_var = tk.StringVar(value="Total: $0.00")
        tk.Label(right, textvariable=self.total_var, font=(FONT, 10, "bold"), bg=CARD, fg=TEXT).grid(
            row=8, column=0, columnspan=2, sticky="e", pady=(3, 7)
        )

        actions = tk.Frame(right, bg=CARD)
        actions.grid(row=9, column=0, columnspan=2, sticky="ew")
        self.ordered_btn = self._button(actions, "Mark Ordered", self.mark_ordered)
        self.ordered_btn.pack(side="left")
        self.shipped_btn = self._button(actions, "Mark Shipped", self.mark_shipped, bg="#805ad5")
        self.shipped_btn.pack(side="left", padx=5)
        self.receive_btn = self._button(actions, "Receive Stock", self.open_receive, bg=SUCCESS)
        self.receive_btn.pack(side="left")
        self.cancel_btn = self._button(actions, "Cancel Order", self.cancel_order, bg=DANGER)
        self.cancel_btn.pack(side="right")

        if not self.can_manage:
            for b in (self.ordered_btn, self.shipped_btn, self.receive_btn, self.cancel_btn):
                b.configure(state="disabled")

    def _build_status(self):
        self.status_message = tk.StringVar(value="Ready")
        self.status_label = tk.Label(
            self.root, textvariable=self.status_message, font=(FONT, 9), bg="#edf2f7",
            fg=MUTED, anchor="w", padx=12, pady=5
        )
        self.status_label.pack(fill="x", side="bottom")

    def _status(self, message, error=False, success=False):
        self.status_message.set(message)
        self.status_label.configure(fg=DANGER if error else SUCCESS if success else MUTED)

    def clear_details(self):
        self.selected_id = None
        for v in self.detail_vars.values():
            v.set("—")
        for item in self.line_tree.get_children():
            self.line_tree.delete(item)
        self.total_var.set("Total: $0.00")
        self._update_actions(None)

    def refresh(self):
        ok_s, _, statuses = orders.available_statuses()
        if ok_s:
            current = self.status_var.get()
            values = ["all"] + statuses
            self.status_combo["values"] = values
            if current not in values:
                self.status_var.set("all")
        ok, msg, rows = orders.list_orders(self.filter_var.get(), self.status_var.get())
        if not ok:
            self._status(msg, error=True)
            return
        selected = self.selected_id
        for item in self.tree.get_children():
            self.tree.delete(item)
        selected_iid = None
        for r in rows:
            iid = str(r["supplier_order_id"])
            self.tree.insert("", "end", iid=iid, values=(
                r["supplier_order_id"], r["supplier_name"], r["status_label"],
                str(r["order_date"] or "")[:10], str(r["expected_date"] or "")[:10], r["total"]
            ))
            if r["supplier_order_id"] == selected:
                selected_iid = iid
        self.count_label.configure(text=msg)
        if selected_iid:
            self.tree.selection_set(selected_iid)
            self.tree.see(selected_iid)
            self.load_details(selected)
        elif selected is not None:
            self.clear_details()

    def on_select(self, _event=None):
        sel = self.tree.selection()
        if not sel:
            return
        self.load_details(int(sel[0]))

    def load_details(self, order_id):
        ok, msg, data = orders.get_order(order_id)
        if not ok:
            self._status(msg, error=True)
            return
        self.selected_id = order_id
        self.detail_vars["order"].set(f"#{order_id}")
        self.detail_vars["supplier"].set(data["supplier_name"])
        self.detail_vars["status"].set(data["status_label"])
        self.detail_vars["order_date"].set(str(data.get("order_date") or "")[:10] or "—")
        self.detail_vars["expected"].set(str(data.get("expected_date") or "")[:10] or "—")
        self.detail_vars["received"].set(str(data.get("received_date") or "")[:10] or "—")
        for item in self.line_tree.get_children():
            self.line_tree.delete(item)
        for line in data["items"]:
            label = line["title"] + (f" — {line['author']}" if line.get("author") else "")
            self.line_tree.insert("", "end", iid=str(line["book_id"]), values=(
                label, line["quantity_ordered"], line["quantity_received"], line["remaining"],
                line["unit_cost"], line["line_total"]
            ))
        self.total_var.set(f"Total: {data['total']}")
        self._update_actions(data)
        self._status(msg)

    def _update_actions(self, data):
        buttons = (self.ordered_btn, self.shipped_btn, self.receive_btn, self.cancel_btn)
        if not self.can_manage or not data:
            for b in buttons:
                b.configure(state="disabled")
            return
        status = data["status"]
        initial = "pending" if data.get("ordered_status") == "ordered" else "draft"
        self.ordered_btn.configure(
            text="Mark Ordered" if data.get("ordered_status") == "ordered" else "Submit Order",
            state="normal" if status == initial else "disabled"
        )
        self.shipped_btn.configure(
            state="normal"
            if data.get("supports_shipped") and status == data.get("ordered_status")
            else "disabled"
        )
        receive_allowed = {data.get("ordered_status"), "partially_received"}
        if data.get("supports_shipped"):
            receive_allowed.add("shipped")
        self.receive_btn.configure(state="normal" if status in receive_allowed else "disabled")
        can_cancel = status not in ("received", "cancelled") and all(i["quantity_received"] == 0 for i in data["items"])
        self.cancel_btn.configure(state="normal" if can_cancel else "disabled")

    def open_new_order(self):
        if not self.can_manage:
            return
        NewOrderDialog(self.root, on_created=self._after_created)

    def _after_created(self, order_id, message):
        self.selected_id = order_id
        self.status_var.set("all")
        self.refresh()
        if self.tree.exists(str(order_id)):
            self.tree.selection_set(str(order_id))
            self.tree.see(str(order_id))
            self.load_details(order_id)
        self._status(message, success=True)

    def mark_ordered(self):
        if not self.selected_id:
            return
        ok, msg, _ = orders.mark_ordered(self.selected_id)
        if not ok:
            messagebox.showerror("Supplier Order", msg, parent=self.root)
            self._status(msg, error=True)
            return
        self.refresh(); self.load_details(self.selected_id); self._status(msg, success=True)

    def mark_shipped(self):
        if not self.selected_id:
            return
        ok, msg, _ = orders.mark_shipped(self.selected_id)
        if not ok:
            messagebox.showerror("Supplier Order", msg, parent=self.root)
            self._status(msg, error=True)
            return
        self.refresh(); self.load_details(self.selected_id); self._status(msg, success=True)

    def cancel_order(self):
        if not self.selected_id:
            return
        if not messagebox.askyesno("Cancel Supplier Order", "Cancel this supplier order?", parent=self.root):
            return
        ok, msg, _ = orders.cancel_order(self.selected_id)
        if not ok:
            messagebox.showerror("Supplier Order", msg, parent=self.root)
            self._status(msg, error=True)
            return
        self.refresh(); self.load_details(self.selected_id); self._status(msg, success=True)

    def open_receive(self):
        if not self.selected_id:
            return
        ReceiveDialog(self.root, self.selected_id, on_received=self._after_received)

    def _after_received(self, message):
        self.refresh()
        if self.selected_id:
            self.load_details(self.selected_id)
        self._status(message, success=True)


class NewOrderDialog:
    def __init__(self, parent, on_created):
        self.parent = parent
        self.on_created = on_created
        self.root = tk.Toplevel(parent)
        self.root.title("Create Supplier Order")
        self.root.geometry("880x610")
        self.root.minsize(820, 560)
        self.root.configure(bg=BG)
        self.root.transient(parent)
        self.root.grab_set()
        self.lines = {}
        self.suppliers = {}
        self.books = {}
        self._build()
        self._load_suppliers()
        self._load_books()

    def _build(self):
        card = tk.Frame(self.root, bg=CARD, padx=16, pady=16, relief="ridge", bd=1)
        card.pack(fill="both", expand=True, padx=14, pady=14)
        card.columnconfigure(1, weight=1)
        card.rowconfigure(7, weight=1)

        tk.Label(card, text="New Supplier Order", font=(FONT, 13, "bold"), bg=CARD, fg=TEXT).grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 10))
        tk.Label(card, text="Supplier", font=(FONT, 9, "bold"), bg=CARD, fg=TEXT).grid(row=1, column=0, sticky="w")
        self.supplier_var = tk.StringVar()
        self.supplier_combo = ttk.Combobox(card, textvariable=self.supplier_var, state="readonly")
        self.supplier_combo.grid(row=1, column=1, sticky="ew", padx=(6, 12))
        tk.Label(card, text="Expected date", font=(FONT, 9, "bold"), bg=CARD, fg=TEXT).grid(row=1, column=2, sticky="w")
        self.expected_var = tk.StringVar(value=(date.today() + timedelta(days=7)).isoformat())
        tk.Entry(card, textvariable=self.expected_var, width=13, relief="solid", bd=1).grid(row=1, column=3, sticky="w", padx=(6, 0), ipady=3)

        ttk.Separator(card).grid(row=2, column=0, columnspan=4, sticky="ew", pady=10)
        tk.Label(card, text="Add Books", font=(FONT, 10, "bold"), bg=CARD, fg=TEXT).grid(row=3, column=0, columnspan=4, sticky="w")

        self.book_filter = tk.StringVar()
        tk.Entry(card, textvariable=self.book_filter, relief="solid", bd=1).grid(row=4, column=0, columnspan=2, sticky="ew", pady=(5, 5), ipady=3)
        tk.Button(card, text="Find Books", command=self._load_books, bg="#4a5568", fg="white", relief="flat").grid(row=4, column=2, padx=(8, 4))
        tk.Button(card, text="Show All", command=self._show_all_books, bg="#edf2f7", fg=TEXT, relief="flat").grid(row=4, column=3)

        self.book_var = tk.StringVar()
        self.book_combo = ttk.Combobox(card, textvariable=self.book_var, state="readonly")
        self.book_combo.grid(row=5, column=0, columnspan=2, sticky="ew")
        self.qty_var = tk.StringVar(value="1")
        self.cost_var = tk.StringVar(value="0.00")
        qf = tk.Frame(card, bg=CARD)
        qf.grid(row=5, column=2, columnspan=2, sticky="e")
        tk.Label(qf, text="Qty", bg=CARD, fg=TEXT, font=(FONT, 9, "bold")).pack(side="left")
        tk.Entry(qf, textvariable=self.qty_var, width=7, relief="solid", bd=1).pack(side="left", padx=(4, 10), ipady=2)
        tk.Label(qf, text="Unit cost $", bg=CARD, fg=TEXT, font=(FONT, 9, "bold")).pack(side="left")
        tk.Entry(qf, textvariable=self.cost_var, width=9, relief="solid", bd=1).pack(side="left", padx=(4, 6), ipady=2)
        tk.Button(qf, text="Add", command=self.add_line, bg=PRIMARY, fg="white", relief="flat").pack(side="left")

        self.line_tree = ttk.Treeview(card, columns=("book", "qty", "cost", "total"), show="headings")
        for c, h, w in (("book", "Book", 430), ("qty", "Qty", 60), ("cost", "Unit Cost", 90), ("total", "Line Total", 95)):
            self.line_tree.heading(c, text=h); self.line_tree.column(c, width=w, anchor="w", stretch=c == "book")
        self.line_tree.grid(row=7, column=0, columnspan=4, sticky="nsew", pady=(10, 4))

        lower = tk.Frame(card, bg=CARD)
        lower.grid(row=8, column=0, columnspan=4, sticky="ew")
        tk.Button(lower, text="Remove Selected", command=self.remove_line, bg="#edf2f7", fg=TEXT, relief="flat").pack(side="left")
        self.total_var = tk.StringVar(value="Order total: $0.00")
        tk.Label(lower, textvariable=self.total_var, font=(FONT, 10, "bold"), bg=CARD, fg=TEXT).pack(side="right")

        actions = tk.Frame(card, bg=CARD)
        actions.grid(row=9, column=0, columnspan=4, sticky="ew", pady=(12, 0))
        tk.Button(actions, text="Cancel", command=self.root.destroy, bg="#edf2f7", fg=TEXT, relief="flat", padx=12, pady=6).pack(side="right")
        tk.Button(actions, text="Create Order", command=self.create, bg=SUCCESS, fg="white", relief="flat", padx=12, pady=6).pack(side="right", padx=(0, 8))

    def _load_suppliers(self):
        ok, msg, rows = orders.list_active_suppliers()
        if not ok:
            messagebox.showerror("Supplier Order", msg, parent=self.root); return
        self.suppliers = {f"{r['supplier_name']}  [#{r['supplier_id']}]": r["supplier_id"] for r in rows}
        self.supplier_combo["values"] = list(self.suppliers)
        if self.suppliers and not self.supplier_var.get():
            self.supplier_combo.current(0)

    def _load_books(self):
        ok, msg, rows = orders.list_orderable_books(self.book_filter.get())
        if not ok:
            messagebox.showerror("Supplier Order", msg, parent=self.root); return
        self.books = {}
        values = []
        for r in rows:
            label = f"{r['title']} — {r.get('author') or 'Unknown author'} | ISBN {r['isbn']} | Stock {r['quantity']} [#{r['book_id']}]"
            self.books[label] = r
            values.append(label)
        self.book_combo["values"] = values
        self.book_var.set(values[0] if values else "")

    def _show_all_books(self):
        self.book_filter.set(""); self._load_books()

    def add_line(self):
        label = self.book_var.get()
        if not label or label not in self.books:
            messagebox.showerror("Supplier Order", "Select a book to add.", parent=self.root); return
        book = self.books[label]
        try:
            qty = int(self.qty_var.get().strip())
            if qty < 1: raise ValueError
        except ValueError:
            messagebox.showerror("Supplier Order", "Quantity must be a whole number of at least 1.", parent=self.root); return
        try:
            cost = float(self.cost_var.get().replace("$", "").replace(",", ""))
            if cost < 0: raise ValueError
        except ValueError:
            messagebox.showerror("Supplier Order", "Unit cost must be a valid non-negative amount.", parent=self.root); return
        book_id = book["book_id"]
        self.lines[book_id] = {"book_id": book_id, "quantity": qty, "unit_cost": f"{cost:.2f}", "label": label}
        if self.line_tree.exists(str(book_id)):
            self.line_tree.delete(str(book_id))
        self.line_tree.insert("", "end", iid=str(book_id), values=(book["title"], qty, f"${cost:,.2f}", f"${qty*cost:,.2f}"))
        self._update_total()

    def remove_line(self):
        for iid in self.line_tree.selection():
            self.lines.pop(int(iid), None); self.line_tree.delete(iid)
        self._update_total()

    def _update_total(self):
        total = sum(v["quantity"] * float(v["unit_cost"]) for v in self.lines.values())
        self.total_var.set(f"Order total: ${total:,.2f}")

    def create(self):
        supplier_label = self.supplier_var.get()
        supplier_id = self.suppliers.get(supplier_label)
        ok, msg, order_id = orders.create_order(supplier_id, self.expected_var.get(), self.lines.values())
        if not ok:
            messagebox.showerror("Supplier Order", msg, parent=self.root); return
        self.root.destroy()
        self.on_created(order_id, msg)


class ReceiveDialog:
    def __init__(self, parent, order_id, on_received):
        self.parent = parent
        self.order_id = order_id
        self.on_received = on_received
        self.root = tk.Toplevel(parent)
        self.root.title(f"Receive Supplier Order #{order_id}")
        self.root.geometry("650x470")
        self.root.configure(bg=BG)
        self.root.transient(parent)
        self.root.grab_set()
        self.entries = {}
        self.data = None
        self._build()

    def _build(self):
        ok, msg, data = orders.get_order(self.order_id)
        if not ok:
            messagebox.showerror("Supplier Order", msg, parent=self.root); self.root.destroy(); return
        self.data = data
        card = tk.Frame(self.root, bg=CARD, padx=16, pady=16, relief="ridge", bd=1)
        card.pack(fill="both", expand=True, padx=14, pady=14)
        card.columnconfigure(0, weight=1)
        tk.Label(card, text=f"Receive Order #{self.order_id}", font=(FONT, 13, "bold"), bg=CARD, fg=TEXT).grid(row=0, column=0, columnspan=5, sticky="w")
        tk.Label(card, text=f"Supplier: {data['supplier_name']}  |  Current status: {data['status_label']}", font=(FONT, 9), bg=CARD, fg=MUTED).grid(row=1, column=0, columnspan=5, sticky="w", pady=(2, 10))

        headers = ("Book", "Ordered", "Already Received", "Remaining", "Receive Now")
        for col, h in enumerate(headers):
            tk.Label(card, text=h, font=(FONT, 9, "bold"), bg="#edf2f7", fg=TEXT, padx=5, pady=5).grid(row=2, column=col, sticky="ew")

        rownum = 3
        for line in data["items"]:
            if line["remaining"] <= 0:
                continue
            tk.Label(card, text=line["title"], bg=CARD, fg=TEXT, anchor="w").grid(row=rownum, column=0, sticky="ew", pady=3)
            tk.Label(card, text=str(line["quantity_ordered"]), bg=CARD, fg=TEXT).grid(row=rownum, column=1)
            tk.Label(card, text=str(line["quantity_received"]), bg=CARD, fg=TEXT).grid(row=rownum, column=2)
            tk.Label(card, text=str(line["remaining"]), bg=CARD, fg=TEXT).grid(row=rownum, column=3)
            var = tk.StringVar(value=str(line["remaining"]))
            self.entries[line["book_id"]] = var
            tk.Entry(card, textvariable=var, width=8, relief="solid", bd=1).grid(row=rownum, column=4, padx=(8, 0), ipady=2)
            rownum += 1

        tk.Label(card, text="Enter 0 for any line you are not receiving in this shipment.", font=(FONT, 8), bg=CARD, fg=MUTED).grid(row=rownum, column=0, columnspan=5, sticky="w", pady=(10, 0))
        rownum += 1
        actions = tk.Frame(card, bg=CARD)
        actions.grid(row=rownum, column=0, columnspan=5, sticky="ew", pady=(14, 0))
        tk.Button(actions, text="Cancel", command=self.root.destroy, bg="#edf2f7", fg=TEXT, relief="flat", padx=12, pady=6).pack(side="right")
        tk.Button(actions, text="Receive Inventory", command=self.receive, bg=SUCCESS, fg="white", relief="flat", padx=12, pady=6).pack(side="right", padx=(0, 8))

    def receive(self):
        receipts = {}
        for book_id, var in self.entries.items():
            text = var.get().strip()
            try:
                qty = int(text)
            except ValueError:
                messagebox.showerror("Supplier Order", "Received quantities must be whole numbers.", parent=self.root); return
            if qty < 0:
                messagebox.showerror("Supplier Order", "Received quantities cannot be negative.", parent=self.root); return
            if qty > 0:
                receipts[book_id] = qty
        if not receipts:
            messagebox.showerror("Supplier Order", "Enter at least one quantity to receive.", parent=self.root); return
        ok, msg, _ = orders.receive_order(self.order_id, receipts)
        if not ok:
            messagebox.showerror("Supplier Order", msg, parent=self.root); return
        self.root.destroy()
        self.on_received(msg)


if __name__ == "__main__":
    root = tk.Tk(); root.withdraw()
    open_supplier_orders(root)
    root.mainloop()
