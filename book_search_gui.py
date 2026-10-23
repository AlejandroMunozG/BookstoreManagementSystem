"""Tkinter interface for Sprint 1 task S1-T06 Book Search (EP-05)."""

import tkinter as tk
from tkinter import ttk

import auth_service
import book_search_service as search

BG = "#f4f6f9"
CARD = "#ffffff"
PRIMARY = "#2b6cb0"
PRIMARY_DARK = "#2c5282"
TEXT = "#2d3748"
MUTED = "#718096"
DANGER = "#c53030"
SUCCESS = "#2f855a"
FONT = "Helvetica"

FIELD_OPTIONS = {
    "All fields": "all",
    "Title": "title",
    "Author": "author",
    "ISBN": "isbn",
}


class BookSearchWindow:
    def __init__(self, root):
        self.root = root
        root.title("Bookstore Management System - Book Search")
        root.geometry("1080x650")
        root.minsize(620, 480)
        root.configure(bg=BG)

        self._style()
        self._build_header()
        self._build_status_bar()
        self._build_body()
        self.refresh()

    def _style(self):
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(
            "Treeview", font=(FONT, 10), rowheight=27,
            background=CARD, fieldbackground=CARD, foreground=TEXT
        )
        style.configure(
            "Treeview.Heading", font=(FONT, 10, "bold"),
            background="#edf2f7", foreground=TEXT, relief="flat"
        )
        style.map("Treeview", background=[("selected", "#bee3f8")], foreground=[("selected", TEXT)])

    def _build_header(self):
        header = tk.Frame(self.root, bg=PRIMARY, padx=20, pady=12)
        header.pack(fill="x")
        tk.Label(
            header, text="Book Search", font=(FONT, 14, "bold"), bg=PRIMARY, fg="white"
        ).pack(side="left")
        user = auth_service.get_current_user() or {}
        who = f"User: {user.get('username') or '-'}  |  Role: {(user.get('role') or '-').upper()}"
        tk.Label(header, text=who, font=(FONT, 10), bg=PRIMARY, fg="#bee3f8").pack(side="right")

    def _build_body(self):
        body = tk.Frame(self.root, bg=BG)
        body.pack(fill="both", expand=True, padx=16, pady=12)
        body.rowconfigure(1, weight=1)
        body.columnconfigure(0, weight=1)

        search_card = tk.Frame(body, bg=CARD, padx=14, pady=12, relief="ridge", bd=1)
        search_card.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        search_card.columnconfigure(2, weight=1)

        tk.Label(search_card, text="Search by", font=(FONT, 10, "bold"), bg=CARD, fg=TEXT).grid(
            row=0, column=0, sticky="w"
        )
        self.field_var = tk.StringVar(value="All fields")
        field_box = ttk.Combobox(
            search_card, textvariable=self.field_var, values=list(FIELD_OPTIONS),
            state="readonly", width=13
        )
        field_box.grid(row=0, column=1, sticky="w", padx=(8, 10), ipady=2)

        self.search_var = tk.StringVar()
        entry = tk.Entry(
            search_card, textvariable=self.search_var, font=(FONT, 11), relief="solid", bd=1
        )
        entry.grid(row=0, column=2, sticky="ew", padx=(0, 8), ipady=4)
        entry.bind("<Return>", lambda _e: self.refresh())

        tk.Button(
            search_card, text="Search", command=self.refresh, font=(FONT, 10, "bold"),
            bg=PRIMARY, fg="white", activebackground=PRIMARY_DARK,
            activeforeground="white", relief="flat", cursor="hand2", padx=12, pady=4
        ).grid(row=0, column=3, padx=(0, 6))

        tk.Button(
            search_card, text="Clear", command=self.clear_search, font=(FONT, 10),
            bg="#edf2f7", fg=TEXT, relief="flat", cursor="hand2", padx=12, pady=4
        ).grid(row=0, column=4)

        self.show_inactive = tk.BooleanVar(value=False)
        tk.Checkbutton(
            search_card, text="Show inactive/discontinued", variable=self.show_inactive,
            bg=CARD, fg=TEXT, activebackground=CARD, command=self.refresh
        ).grid(row=1, column=0, columnspan=3, sticky="w", pady=(8, 0))

        tk.Label(
            search_card,
            text="Search by title, author, or ISBN. Partial words and numbers are supported.",
            font=(FONT, 9), bg=CARD, fg=MUTED
        ).grid(row=1, column=2, columnspan=3, sticky="e", pady=(8, 0))

        results_card = tk.Frame(body, bg=CARD, padx=14, pady=12, relief="ridge", bd=1)
        results_card.grid(row=1, column=0, sticky="nsew")
        results_card.rowconfigure(1, weight=1)
        results_card.columnconfigure(0, weight=1)

        top = tk.Frame(results_card, bg=CARD)
        top.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        tk.Label(top, text="Catalog Results", font=(FONT, 12, "bold"), bg=CARD, fg=TEXT).pack(side="left")
        self.count_label = tk.Label(top, text="", font=(FONT, 9), bg=CARD, fg=MUTED)
        self.count_label.pack(side="right")

        tree_frame = tk.Frame(results_card, bg=CARD)
        tree_frame.grid(row=1, column=0, sticky="nsew")
        tree_frame.rowconfigure(0, weight=1)
        tree_frame.columnconfigure(0, weight=1)

        cols = ("isbn", "title", "author", "price", "qty", "availability")
        heads = ("ISBN", "Title", "Author", "Price", "Qty", "Availability")
        widths = (135, 240, 210, 90, 70, 125)
        anchors = ("w", "w", "w", "e", "e", "w")
        self.tree = ttk.Treeview(tree_frame, columns=cols, show="headings", selectmode="browse")
        for col, head, width, anchor in zip(cols, heads, widths, anchors):
            self.tree.heading(col, text=head)
            self.tree.column(col, width=width, minwidth=65, anchor=anchor, stretch=False)

        yscroll = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        xscroll = ttk.Scrollbar(tree_frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=yscroll.set, xscrollcommand=xscroll.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        yscroll.grid(row=0, column=1, sticky="ns")
        xscroll.grid(row=1, column=0, sticky="ew")

    def _build_status_bar(self):
        self.status = tk.Label(
            self.root, text="", font=(FONT, 10), bg="#edf2f7", fg=TEXT,
            anchor="w", padx=16, pady=6
        )
        self.status.pack(fill="x", side="bottom")

    def clear_search(self):
        self.search_var.set("")
        self.field_var.set("All fields")
        self.show_inactive.set(False)
        self.refresh()

    def refresh(self):
        field = FIELD_OPTIONS.get(self.field_var.get(), "all")
        ok, message, rows = search.search_books(
            self.search_var.get(), field, self.show_inactive.get()
        )
        self.tree.delete(*self.tree.get_children())
        if not ok:
            self.count_label.configure(text="0 books")
            self.status.configure(text=message, fg=DANGER)
            return

        for book in rows:
            price = "Not set" if book["price_cents"] is None else f"${book['price_cents'] / 100:,.2f}"
            self.tree.insert(
                "", "end", iid=str(book["book_id"]),
                values=(book["isbn"], book["title"], book["author"], price,
                        book["quantity"], book["availability"])
            )

        noun = "book" if len(rows) == 1 else "books"
        self.count_label.configure(text=f"{len(rows)} {noun}")
        self.status.configure(text=message, fg=SUCCESS if rows else TEXT)


def open_book_search(parent=None):
    """Open the read-only Book Search window."""
    if parent is not None:
        win = tk.Toplevel(parent)
    else:
        win = tk.Tk()
    BookSearchWindow(win)
    if parent is None:
        win.mainloop()
    return win
