"""
Bookstore Management System
Module: inventory_gui.py
Author: Joseph Owens (Development Team)
Sprint: Sprint 1 (October 6-19, 2026)
Task: S1-T04 - Inventory management interface (EP-04)
Description: Tkinter screen for adding, editing, viewing, deactivating /
             reactivating, and adjusting stock for books. Shows title, author,
             ISBN, price, quantity and availability for every book. All rules
             are enforced in inventory_service.py; this screen only collects
             input and displays the service's safe messages.

Layout
 +--------------------------------------------------------------------------+
 | Header: Inventory Management   User | Role                               |
 +--------------------------------------+-----------------------------------+
 | Filter [__________] [x] Show inactive| BOOK DETAILS                      |
 | +----------------------------------+ | ISBN / Title / Author / Price     |
 | | ISBN | Title | Author | Price |  | | Quantity (add only) / Reorder lvl |
 | | Qty | Reorder | Availability     | | Availability: In stock            |
 | |  ...                             | | [New] [Save] [Deactivate]         |
 | +----------------------------------+ | ADJUST STOCK                      |
 | 12 books shown                       | Change (+/-) [__] Reason [______] |
 |                                      | [Apply adjustment]                |
 |                                      | Recent adjustments list           |
 +--------------------------------------+-----------------------------------+
 | Status message bar                                                       |
 +--------------------------------------------------------------------------+
"""

import tkinter as tk
from tkinter import ttk, messagebox

import auth_service
import inventory_service as inv
from ui_widgets import FlatButton, entry_colors

# palette shared with login_gui.py / main.py
BG = "#f4f6f9"
CARD = "white"
PRIMARY = "#2b6cb0"
PRIMARY_DARK = "#2c5282"
TEXT = "#2d3748"
MUTED = "#718096"
DANGER = "#e53e3e"
SUCCESS = "#2f855a"
FONT = "Helvetica"

STATUS_TAGS = {
    "In stock": "#2f855a",
    "Low stock": "#b7791f",
    "Out of stock": "#c53030",
    "Inactive": "#a0aec0",
}


class InventoryWindow:
    def __init__(self, root):
        self.root = root
        self.selected_id = None
        self.selected_active = True

        root.title("Bookstore Management System - Inventory")
        root.geometry("1180x720")
        root.minsize(1060, 680)
        root.configure(bg=BG)

        self._style()
        self._build_header()
        self._build_status_bar()  # packed before the body so it is never squeezed out
        self._build_body()

        self.clear_form()
        self.refresh()

    # ------------------------------------------------------------------ layout
    def _style(self):
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("Treeview", font=(FONT, 10), rowheight=26, background=CARD,
                        fieldbackground=CARD, foreground=TEXT)
        style.configure("Treeview.Heading", font=(FONT, 10, "bold"), background="#edf2f7",
                        foreground=TEXT, relief="flat")
        style.map("Treeview", background=[("selected", "#bee3f8")], foreground=[("selected", TEXT)])

    def _build_header(self):
        header = tk.Frame(self.root, bg=PRIMARY, padx=20, pady=12)
        header.pack(fill="x")
        tk.Label(header, text="Inventory Management", font=(FONT, 14, "bold"),
                 bg=PRIMARY, fg="white").pack(side="left")
        user = auth_service.get_current_user()
        who = f"User: {user.get('username') or '-'}  |  Role: {(user.get('role') or '-').upper()}"
        tk.Label(header, text=who, font=(FONT, 10), bg=PRIMARY, fg="#bee3f8").pack(side="right")

    def _build_body(self):
        body = tk.Frame(self.root, bg=BG)
        body.pack(fill="both", expand=True, padx=16, pady=12)
        body.columnconfigure(0, weight=3)
        body.columnconfigure(1, weight=2, minsize=360)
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
        tk.Label(bar, text="Filter", font=(FONT, 10, "bold"), bg=CARD, fg=TEXT).pack(side="left")
        self.filter_var = tk.StringVar()
        self.filter_var.trace_add("write", lambda *_: self.refresh())
        tk.Entry(bar, textvariable=self.filter_var, font=(FONT, 11), relief="solid", bd=1,
                 width=30, **entry_colors(fg=TEXT)).pack(side="left", padx=8, ipady=3)
        self.show_inactive = tk.BooleanVar(value=False)
        tk.Checkbutton(bar, text="Show inactive", variable=self.show_inactive, bg=CARD,
                       fg=TEXT, activebackground=CARD, command=self.refresh).pack(side="left")

        cols = ("isbn", "title", "author", "price", "qty", "reorder", "availability")
        heads = ("ISBN", "Title", "Author(s)", "Price", "Qty", "Reorder", "Availability")
        widths = (122, 165, 125, 80, 45, 60, 95)
        anchors = ("w", "w", "w", "e", "e", "e", "w")
        tree_frame = tk.Frame(card, bg=CARD)
        tree_frame.grid(row=1, column=0, sticky="nsew")
        tree_frame.rowconfigure(0, weight=1)
        tree_frame.columnconfigure(0, weight=1)
        self.tree = ttk.Treeview(tree_frame, columns=cols, show="headings", selectmode="browse")
        for c, h, w, a in zip(cols, heads, widths, anchors):
            self.tree.heading(c, text=h)
            self.tree.column(c, width=w, anchor=a, stretch=c in ("title", "author"))
        for status, color in STATUS_TAGS.items():
            self.tree.tag_configure(status, foreground=color if status == "Inactive" else TEXT)
        self.tree.tag_configure("Out of stock", foreground="#c53030")
        self.tree.tag_configure("Low stock", foreground="#975a16")
        scroll = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        self.tree.bind("<<TreeviewSelect>>", self.on_select)

        self.count_label = tk.Label(card, text="", font=(FONT, 9), bg=CARD, fg=MUTED, anchor="w")
        self.count_label.grid(row=2, column=0, sticky="ew", pady=(6, 0))

    def _labeled_entry(self, parent, row, label, width=28):
        tk.Label(parent, text=label, font=(FONT, 10, "bold"), bg=CARD, fg=TEXT,
                 anchor="w").grid(row=row, column=0, sticky="w", pady=3)
        entry = tk.Entry(parent, font=(FONT, 11), relief="solid", bd=1, width=width,
                         disabledbackground="#edf2f7", disabledforeground=MUTED,
                         **entry_colors(fg=TEXT))
        entry.grid(row=row, column=1, sticky="ew", pady=3, ipady=3)
        return entry

    def _button(self, parent, text, command, bg=PRIMARY, fg="white"):
        # FlatButton: tk.Button ignores colors on macOS, which hid white button text
        return FlatButton(parent, text=text, command=command, font=(FONT, 10, "bold"), bg=bg,
                          fg=fg, padx=10, pady=4)

    def _build_form_panel(self, parent):
        card = self._card(parent)
        card.grid(row=0, column=1, sticky="nsew")
        card.columnconfigure(1, weight=1)

        self.form_title = tk.Label(card, text="", font=(FONT, 12, "bold"), bg=CARD, fg=TEXT)
        self.form_title.grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 6))

        self.isbn_entry = self._labeled_entry(card, 1, "ISBN")
        self.title_entry = self._labeled_entry(card, 2, "Title")
        self.author_entry = self._labeled_entry(card, 3, "Author(s)")
        self.price_entry = self._labeled_entry(card, 4, "Price ($)")
        self.qty_entry = self._labeled_entry(card, 5, "Quantity")
        self.reorder_entry = self._labeled_entry(card, 6, "Reorder level")

        tk.Label(card, text="Availability", font=(FONT, 10, "bold"), bg=CARD, fg=TEXT,
                 anchor="w").grid(row=7, column=0, sticky="w", pady=3)
        self.avail_label = tk.Label(card, text="-", font=(FONT, 10, "bold"), bg=CARD, fg=MUTED,
                                    anchor="w")
        self.avail_label.grid(row=7, column=1, sticky="w", pady=3)

        btns = tk.Frame(card, bg=CARD)
        btns.grid(row=8, column=0, columnspan=2, sticky="ew", pady=(8, 4))
        self._button(btns, "New", self.clear_form, bg="#edf2f7", fg=TEXT).pack(side="left")
        self.save_btn = self._button(btns, "Add book", self.save)
        self.save_btn.pack(side="left", padx=6)
        self.active_btn = self._button(btns, "Deactivate", self.toggle_active, bg=DANGER)
        self.active_btn.pack(side="right")

        ttk.Separator(card).grid(row=9, column=0, columnspan=2, sticky="ew", pady=10)

        tk.Label(card, text="Adjust Stock", font=(FONT, 12, "bold"), bg=CARD,
                 fg=TEXT).grid(row=10, column=0, columnspan=2, sticky="w")
        self.change_entry = self._labeled_entry(card, 11, "Change (+/-)")
        self.reason_entry = self._labeled_entry(card, 12, "Reason")
        self.adjust_btn = self._button(card, "Apply adjustment", self.apply_adjustment)
        self.adjust_btn.grid(row=13, column=1, sticky="e", pady=(4, 6))

        tk.Label(card, text="Recent adjustments", font=(FONT, 9, "bold"), bg=CARD,
                 fg=MUTED).grid(row=14, column=0, columnspan=2, sticky="w")
        self.history = tk.Listbox(card, height=4, font=(FONT, 9), relief="flat", bg="#f7fafc",
                                  fg=TEXT, highlightthickness=0)
        self.history.grid(row=15, column=0, columnspan=2, sticky="ew")

        self.root.bind("<Return>", lambda e: self.save() if e.widget in self._detail_entries() else None)

    def _build_status_bar(self):
        self.status = tk.Label(self.root, text="", font=(FONT, 10), bg="#edf2f7", fg=TEXT,
                               anchor="w", padx=16, pady=6)
        self.status.pack(fill="x", side="bottom")

    # ---------------------------------------------------------------- helpers
    def _detail_entries(self):
        return (self.isbn_entry, self.title_entry, self.author_entry, self.price_entry,
                self.qty_entry, self.reorder_entry)

    def _set(self, entry, value):
        state = entry.cget("state")
        entry.configure(state="normal")
        entry.delete(0, tk.END)
        entry.insert(0, value)
        entry.configure(state=state)

    def show_message(self, ok, message):
        if message:
            self.status.configure(text=message, fg=SUCCESS if ok else DANGER)

    # ---------------------------------------------------------------- actions
    def refresh(self, keep_selection=True):
        ok, msg, books = inv.list_books(self.filter_var.get(), self.show_inactive.get())
        if not ok:
            self.show_message(False, msg)
            return
        self.tree.delete(*self.tree.get_children())
        for b in books:
            self.tree.insert("", "end", iid=str(b["book_id"]), tags=(b["availability"],), values=(
                b["isbn"], b["title"], b["author"], f"${b['price_cents'] / 100:,.2f}",
                b["quantity"], b["reorder_level"], b["availability"]))
        noun = "book" if len(books) == 1 else "books"
        self.count_label.configure(text=f"{len(books)} {noun} shown")
        if keep_selection and self.selected_id and self.tree.exists(str(self.selected_id)):
            self.tree.selection_set(str(self.selected_id))
            self.tree.see(str(self.selected_id))

    def clear_form(self):
        self.selected_id = None
        self.selected_active = True
        if self.tree.selection():
            self.tree.selection_remove(self.tree.selection())
        self.qty_entry.configure(state="normal")
        for e in self._detail_entries() + (self.change_entry, self.reason_entry):
            self._set(e, "")
        self._set(self.qty_entry, "0")
        self._set(self.reorder_entry, "0")
        self.form_title.configure(text="Add New Book")
        if not self.status.cget("text"):
            self.status.configure(text="Tip: separate multiple authors with a semicolon, "
                                       "for example: Erich Gamma; Richard Helm", fg=MUTED)
        self.save_btn.configure(text="Add book")
        self.active_btn.configure(state="disabled", text="Deactivate", bg="#cbd5e0")
        self.adjust_btn.configure(state="disabled")
        self.change_entry.configure(state="disabled")
        self.reason_entry.configure(state="disabled")
        self.avail_label.configure(text="-", fg=MUTED)
        self.history.delete(0, tk.END)
        self.isbn_entry.focus_set()

    def on_select(self, _event=None):
        sel = self.tree.selection()
        if not sel:
            return
        ok, msg, book = inv.get_book(int(sel[0]))
        if not ok:
            self.show_message(False, msg)
            return
        self.load_book(book)

    def load_book(self, book):
        self.selected_id = book["book_id"]
        self.selected_active = book["active"]
        self.qty_entry.configure(state="normal")
        self._set(self.isbn_entry, book["isbn"])
        self._set(self.title_entry, book["title"])
        self._set(self.author_entry, book["author"])
        self._set(self.price_entry, f"{book['price_cents'] / 100:.2f}")
        self._set(self.qty_entry, str(book["quantity"]))
        self._set(self.reorder_entry, str(book["reorder_level"]))
        # quantity is read-only when editing: stock changes go through Adjust Stock (audited)
        self.qty_entry.configure(state="disabled")
        self.form_title.configure(text="Edit Book")
        self.save_btn.configure(text="Save changes")
        self.avail_label.configure(text=book["availability"],
                                   fg=STATUS_TAGS.get(book["availability"], MUTED))

        can_toggle = auth_service.get_current_user().get("role") in inv.PERMISSIONS["deactivate"]
        if book["active"]:
            self.active_btn.configure(text="Deactivate", bg=DANGER if can_toggle else "#cbd5e0",
                                      state="normal" if can_toggle else "disabled")
        else:
            self.active_btn.configure(text="Reactivate", bg=SUCCESS if can_toggle else "#cbd5e0",
                                      state="normal" if can_toggle else "disabled")
        adj_state = "normal" if book["active"] else "disabled"
        for w in (self.change_entry, self.reason_entry, self.adjust_btn):
            w.configure(state=adj_state)
        self.load_history()

    def load_history(self):
        self.history.delete(0, tk.END)
        if not self.selected_id:
            return
        ok, _, rows = inv.get_adjustment_history(self.selected_id, limit=20)
        for r in rows if ok else []:
            sign = "+" if r["change_qty"] > 0 else ""
            self.history.insert(tk.END, f"{r['adjusted_at'][:16]}  {sign}{r['change_qty']:>4}  "
                                        f"{r['username']}: {r['reason']}")
        if ok and not rows:
            self.history.insert(tk.END, "No adjustments yet.")

    def save(self):
        values = dict(isbn=self.isbn_entry.get(), title=self.title_entry.get(),
                      author=self.author_entry.get(), price=self.price_entry.get(),
                      reorder_level=self.reorder_entry.get())
        if self.selected_id is None:
            ok, msg, book_id = inv.add_book(quantity=self.qty_entry.get(), **values)
        else:
            ok, msg, book_id = inv.update_book(self.selected_id, **values)
        self.show_message(ok, msg)
        if ok:
            self.selected_id = book_id
            self.refresh()
            _, _, book = inv.get_book(book_id)
            if book:
                self.load_book(book)

    def toggle_active(self):
        if self.selected_id is None:
            return
        title = self.title_entry.get().strip()
        if self.selected_active:
            if not messagebox.askyesno(
                    "Deactivate book",
                    f'Deactivate "{title}"?\n\nIt will be hidden from sales and the default '
                    "inventory list. Sales history is kept and it can be reactivated later.",
                    parent=self.root):
                return
            ok, msg, _ = inv.deactivate_book(self.selected_id)
        else:
            ok, msg, _ = inv.reactivate_book(self.selected_id)
        self.show_message(ok, msg)
        if ok:
            if not self.show_inactive.get() and self.selected_active:
                self.show_inactive.set(True)  # keep the book visible after deactivating
            self.refresh()
            _, _, book = inv.get_book(self.selected_id)
            if book:
                self.load_book(book)

    def apply_adjustment(self):
        if self.selected_id is None:
            return
        ok, msg, _ = inv.adjust_stock(self.selected_id, self.change_entry.get(),
                                      self.reason_entry.get())
        self.show_message(ok, msg)
        if ok:
            self._set(self.change_entry, "")
            self._set(self.reason_entry, "")
            self.refresh()
            _, _, book = inv.get_book(self.selected_id)
            if book:
                self.load_book(book)


def open_inventory(parent=None):
    """Open the inventory screen. Called from the main dashboard button."""
    window = tk.Toplevel(parent) if parent is not None else tk.Tk()
    window._inv = InventoryWindow(window)
    return window


# checks script: signs in as the seeded admin and opens the screen on its own
if __name__ == "__main__":
    import database
    database.initialize_db()
    ok, _, msg = auth_service.authenticate("admin", "admin123")
    if not ok:
        print("Could not sign in as admin:", msg)
    else:
        win = open_inventory()
        win.mainloop()
