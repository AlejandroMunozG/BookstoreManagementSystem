"""
Bookstore Management System
Module: test_inventory.py
Author: Joseph Owens (Development Team)
Sprint: Sprint 1 (October 6-19, 2026)
Tasks: S1-T04 / S1-T05 evidence for S1-T11 (normal, invalid, boundary, security tests)
Run:   python -m unittest test_inventory -v
Each test runs against a fresh temporary copy of schema.sql, never bookstore.db.
"""

import os
import sqlite3
import tempfile
import unittest

import auth_service
import database
import inventory_service as inv

HERE = os.path.dirname(os.path.abspath(__file__))
VALID_13 = "978-0-13-468599-1"     # Effective Java 3rd ed. (valid checksum)
VALID_13_CLEAN = "9780134685991"
VALID_10_X = "0-8044-2957-X"       # valid ISBN-10 ending in X
VALID_10_X_AS_13 = "9780804429573"
VALID_10 = "0306406152"            # same book as 9780306406157
VALID_10_AS_13 = "9780306406157"
OTHER_13 = ["9780262033848", "9780201633610", "9780596007126", "9781491950357", "9780132350884"]


def signed_out():
    auth_service.current_session.update(user_id=None, username=None, email=None, role=None)


class InventoryTestBase(unittest.TestCase):
    def setUp(self):
        fd, self.db_path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self._orig_db = database.DB_NAME
        database.DB_NAME = self.db_path
        with open(os.path.join(HERE, "schema.sql")) as f:
            schema = f.read()
        conn = sqlite3.connect(self.db_path)
        conn.executescript(schema)
        conn.execute("INSERT INTO roles (role_id, role_name) VALUES (1,'owner'), (2,'staff');")
        conn.execute("INSERT INTO users (user_id, role_id, username, email, password_hash) "
                     "VALUES (1, 1, 'owner1', 'owner1@example.com', 'x');")
        conn.execute("INSERT INTO users (user_id, role_id, username, email, password_hash) "
                     "VALUES (2, 2, 'staff1', 'staff1@example.com', 'x');")
        conn.commit()
        conn.close()
        self.login("owner")

    def tearDown(self):
        signed_out()
        database.DB_NAME = self._orig_db
        os.remove(self.db_path)

    def login(self, role):
        uid = 1 if role == "owner" else 2
        auth_service.current_session.update(user_id=uid, username=f"{role}1", role=role)

    def add(self, **kw):
        args = dict(isbn=VALID_13, title="Effective Java", author="Joshua Bloch",
                    price="45.99", quantity=5, reorder_level=2)
        args.update(kw)
        return inv.add_book(**args)

    def raw(self, sql, params=()):
        conn = sqlite3.connect(self.db_path)
        try:
            return conn.execute(sql, params).fetchall()
        finally:
            conn.close()

    def status(self, book_id):
        return self.raw("SELECT s.status_name FROM inventory i JOIN inventory_statuses s "
                        "ON s.inventory_status_id = i.inventory_status_id WHERE i.book_id = ?",
                        (book_id,))[0][0]


class TestCreate(InventoryTestBase):
    def test_add_valid_book_fills_all_tables(self):
        ok, msg, book_id = self.add()
        self.assertTrue(ok, msg)
        book = inv.get_book(book_id)[2]
        self.assertEqual(book["isbn"], VALID_13_CLEAN)
        self.assertEqual(book["author"], "Joshua Bloch")
        self.assertEqual(book["price_cents"], 4599)
        self.assertEqual(book["quantity"], 5)
        self.assertEqual(book["availability"], "In stock")
        self.assertEqual(self.raw("SELECT COUNT(*) FROM book_authors"), [(1,)])
        self.assertEqual(self.raw("SELECT sale_price FROM customer_pricing"), [(45.99,)])
        self.assertEqual(self.status(book_id), "in_stock")
        self.assertEqual(self.raw("SELECT change_qty, reason FROM inventory_adjustments"),
                         [(5, "Initial stock")])

    def test_add_with_zero_quantity_creates_no_adjustment(self):
        ok, _, book_id = self.add(quantity=0)
        self.assertTrue(ok)
        self.assertEqual(inv.get_book(book_id)[2]["availability"], "Out of stock")
        self.assertEqual(self.status(book_id), "out_of_stock")
        self.assertEqual(self.raw("SELECT COUNT(*) FROM inventory_adjustments"), [(0,)])

    def test_isbn10_with_x_is_stored_as_isbn13(self):
        ok, msg, book_id = self.add(isbn=VALID_10_X)
        self.assertTrue(ok, msg)
        self.assertEqual(inv.get_book(book_id)[2]["isbn"], VALID_10_X_AS_13)

    def test_duplicate_isbn_rejected_across_formats(self):
        self.assertTrue(self.add(isbn=VALID_10)[0])
        ok, msg, _ = self.add(isbn=VALID_10_AS_13, title="Other")
        self.assertFalse(ok)
        self.assertIn("already exists", msg)
        self.assertEqual(self.raw("SELECT COUNT(*) FROM books"), [(1,)])

    def test_duplicate_detected_against_isbn10_stored_by_another_module(self):
        conn = sqlite3.connect(self.db_path)  # another module stored a digits-only ISBN-10
        conn.execute("INSERT INTO books (isbn, title) VALUES ('0306406152', 'Legacy row');")
        conn.commit()
        conn.close()
        self.assertFalse(self.add(isbn=VALID_10_AS_13)[0])

    def test_invalid_isbns_rejected(self):
        for bad in ["", "   ", "123", "9780134685992", "0306406153", "97801346859AB",
                    "X306406152", "978013468599112"]:
            with self.subTest(isbn=bad):
                self.assertFalse(self.add(isbn=bad)[0])
        self.assertEqual(self.raw("SELECT COUNT(*) FROM books"), [(0,)])

    def test_required_text_fields(self):
        for field in ("title", "author"):
            for bad in ["", "   ", None, "a" * 256, "bad\x00text"]:
                with self.subTest(field=field, value=bad):
                    self.assertFalse(self.add(**{field: bad})[0])
        self.assertFalse(self.add(author=" ; ; ")[0])  # separators only = no author
        self.assertTrue(self.add(title="a" * 255)[0])  # boundary: max length accepted

    def test_text_is_trimmed(self):
        _, _, book_id = self.add(title="  Dune  ", author=" Frank Herbert ")
        book = inv.get_book(book_id)[2]
        self.assertEqual((book["title"], book["author"]), ("Dune", "Frank Herbert"))


class TestAuthors(InventoryTestBase):
    def test_multiple_authors_and_reuse(self):
        _, _, b1 = self.add(isbn=OTHER_13[1], title="Design Patterns",
                            author="Erich Gamma; Richard Helm; Ralph Johnson; John Vlissides")
        _, _, b2 = self.add(isbn=OTHER_13[0], title="Another", author="erich gamma")
        self.assertEqual(inv.get_book(b1)[2]["author"],
                         "Erich Gamma; Richard Helm; Ralph Johnson; John Vlissides")
        self.assertEqual(self.raw("SELECT COUNT(*) FROM authors"), [(4,)])  # Gamma reused
        self.assertEqual(len(inv.list_books("helm")[2]), 1)

    def test_duplicate_names_collapsed_and_limit(self):
        _, _, b = self.add(author="A Writer; a writer; A Writer")
        self.assertEqual(inv.get_book(b)[2]["author"], "A Writer")
        many = "; ".join(f"Author {i}" for i in range(inv.MAX_AUTHORS + 1))
        self.assertFalse(self.add(isbn=VALID_10, author=many)[0])

    def test_update_replaces_authors(self):
        _, _, b = self.add()
        inv.update_book(b, VALID_13, "Effective Java", "Josh Bloch; Guest Editor", "45.99", 2)
        self.assertEqual(inv.get_book(b)[2]["author"], "Josh Bloch; Guest Editor")
        self.assertEqual(self.raw("SELECT COUNT(*) FROM book_authors"), [(2,)])


class TestPriceAndQuantityBoundaries(InventoryTestBase):
    def test_price_boundaries(self):
        accepted = {"0": 0, "0.00": 0, "0.01": 1, "19.99": 1999, "$1,250.50": 125050,
                    "100000.00": inv.MAX_PRICE_CENTS}
        isbns = [VALID_13] + OTHER_13
        for isbn, (text, cents) in zip(isbns, accepted.items()):
            with self.subTest(price=text):
                ok, msg, book_id = self.add(isbn=isbn, price=text)
                self.assertTrue(ok, msg)
                self.assertEqual(inv.get_book(book_id)[2]["price_cents"], cents)

    def test_price_rejections(self):
        for bad in ["-0.01", "-5", "100000.01", "19.999", "abc", "", None, "NaN", "Infinity",
                    "1e3x", True]:
            with self.subTest(price=bad):
                self.assertFalse(self.add(price=bad)[0])

    def test_quantity_boundaries(self):
        self.assertTrue(self.add(quantity="0")[0])
        self.assertTrue(self.add(isbn=VALID_10, quantity=inv.MAX_QUANTITY)[0])
        for bad in [-1, "-1", "3.5", "abc", "", inv.MAX_QUANTITY + 1, True]:
            with self.subTest(quantity=bad):
                self.assertFalse(self.add(isbn=VALID_10_X, quantity=bad)[0])

    def test_reorder_level_boundaries(self):
        self.assertTrue(self.add(reorder_level=inv.MAX_REORDER_LEVEL)[0])
        for bad in [-1, inv.MAX_REORDER_LEVEL + 1, "2.5"]:
            with self.subTest(reorder=bad):
                self.assertFalse(self.add(isbn=VALID_10, reorder_level=bad)[0])


class TestPriceHistory(InventoryTestBase):
    def test_same_day_change_updates_todays_price(self):
        _, _, b = self.add(price="45.99")
        inv.update_book(b, VALID_13, "Effective Java", "Joshua Bloch", "39.50", 2)
        self.assertEqual(self.raw("SELECT sale_price, effective_to FROM customer_pricing"), [(39.5, None)])
        self.assertEqual(inv.get_book(b)[2]["price_cents"], 3950)

    def test_later_change_keeps_history(self):
        _, _, b = self.add(price="45.99")
        conn = sqlite3.connect(self.db_path)  # pretend the first price started 30 days ago
        conn.execute("UPDATE customer_pricing SET effective_from = date('now','-30 day');")
        conn.commit()
        conn.close()
        inv.update_book(b, VALID_13, "Effective Java", "Joshua Bloch", "39.50", 2)
        history = inv.get_price_history(b)[2]
        self.assertEqual([h["price_cents"] for h in history], [3950, 4599])
        self.assertIsNone(history[0]["effective_to"])
        self.assertIsNotNone(history[1]["effective_to"])
        self.assertEqual(inv.get_book(b)[2]["price_cents"], 3950)

    def test_unchanged_price_adds_no_row(self):
        _, _, b = self.add()
        inv.update_book(b, VALID_13, "New Title", "Joshua Bloch", "45.99", 2)
        self.assertEqual(self.raw("SELECT COUNT(*) FROM customer_pricing"), [(1,)])


class TestUpdate(InventoryTestBase):
    def test_update_details(self):
        _, _, book_id = self.add()
        ok, msg, _ = inv.update_book(book_id, VALID_13, "Effective Java, 3rd Ed.", "Joshua Bloch",
                                     "39.50", 4)
        self.assertTrue(ok, msg)
        book = inv.get_book(book_id)[2]
        self.assertEqual((book["title"], book["price_cents"], book["reorder_level"]),
                         ("Effective Java, 3rd Ed.", 3950, 4))
        self.assertEqual(book["quantity"], 5)  # update never changes stock

    def test_update_to_another_books_isbn_rejected(self):
        self.add()
        _, _, second = self.add(isbn=VALID_10, title="Second")
        ok, msg, _ = inv.update_book(second, VALID_13, "Second", "A", "1.00", 0)
        self.assertFalse(ok)
        self.assertIn("already uses", msg)

    def test_update_invalid_input_changes_nothing(self):
        _, _, book_id = self.add()
        self.assertFalse(inv.update_book(book_id, VALID_13, "", "A", "1.00", 0)[0])
        self.assertFalse(inv.update_book(book_id, VALID_13, "T", "A", "-1", 0)[0])
        self.assertEqual(inv.get_book(book_id)[2]["title"], "Effective Java")

    def test_update_missing_book(self):
        self.assertFalse(inv.update_book(999, VALID_13, "T", "A", "1.00", 0)[0])
        self.assertFalse(inv.update_book(None, VALID_13, "T", "A", "1.00", 0)[0])

    def test_reorder_change_resyncs_status(self):
        _, _, book_id = self.add(quantity=3, reorder_level=1)
        self.assertEqual(self.status(book_id), "in_stock")
        inv.update_book(book_id, VALID_13, "Effective Java", "Joshua Bloch", "45.99", 3)
        self.assertEqual(inv.get_book(book_id)[2]["availability"], "Low stock")
        self.assertEqual(self.status(book_id), "low_stock")


class TestDeactivate(InventoryTestBase):
    def test_deactivate_marks_discontinued_and_keeps_record(self):
        _, _, book_id = self.add()
        ok, msg, _ = inv.deactivate_book(book_id)
        self.assertTrue(ok, msg)
        self.assertEqual(self.status(book_id), "discontinued")
        self.assertEqual(inv.list_books()[2], [])
        listed = inv.list_books(include_inactive=True)[2]
        self.assertEqual(listed[0]["availability"], "Inactive")
        self.assertEqual(self.raw("SELECT COUNT(*) FROM books"), [(1,)])  # not deleted

    def test_deactivate_twice_and_reactivate_restores_status(self):
        _, _, book_id = self.add(quantity=2, reorder_level=2)
        inv.deactivate_book(book_id)
        self.assertFalse(inv.deactivate_book(book_id)[0])
        self.assertTrue(inv.reactivate_book(book_id)[0])
        self.assertTrue(inv.get_book(book_id)[2]["active"])
        self.assertEqual(self.status(book_id), "low_stock")

    def test_cannot_adjust_inactive_book(self):
        _, _, book_id = self.add()
        inv.deactivate_book(book_id)
        self.assertFalse(inv.adjust_stock(book_id, 1, "Found")[0])


class TestAdjustStock(InventoryTestBase):
    def test_adjust_up_and_down_with_audit(self):
        _, _, book_id = self.add(quantity=5)
        self.assertEqual(inv.adjust_stock(book_id, "+3", "Found in back room")[2], 8)
        self.login("staff")
        self.assertEqual(inv.adjust_stock(book_id, -8, "Water damage")[2], 0)
        self.assertEqual(self.status(book_id), "out_of_stock")
        history = inv.get_adjustment_history(book_id)[2]
        self.assertEqual([(h["change_qty"], h["username"]) for h in history],
                         [(-8, "staff1"), (3, "owner1"), (5, "owner1")])

    def test_cannot_go_below_zero_and_nothing_is_logged(self):
        _, _, book_id = self.add(quantity=2)
        ok, msg, _ = inv.adjust_stock(book_id, -3, "Damaged")
        self.assertFalse(ok)
        self.assertIn("Only 2 in stock", msg)
        self.assertEqual(inv.get_book(book_id)[2]["quantity"], 2)
        self.assertEqual(self.raw("SELECT COUNT(*) FROM inventory_adjustments"), [(1,)])

    def test_invalid_adjustments(self):
        _, _, book_id = self.add()
        for change, reason in [(0, "x"), ("abc", "x"), ("1.5", "x"), (1, ""), (1, "   "),
                               (1, "r" * 256), (inv.MAX_QUANTITY + 1, "x")]:
            with self.subTest(change=change, reason=reason):
                self.assertFalse(inv.adjust_stock(book_id, change, reason)[0])
        self.assertEqual(inv.get_book(book_id)[2]["quantity"], 5)

    def test_audit_failure_rolls_back_quantity(self):
        """Atomicity: if the audit insert fails, the stock change must not persist."""
        _, _, book_id = self.add(quantity=5)
        auth_service.current_session["user_id"] = 999  # no such user -> FK failure on audit row
        with self.assertLogs("bookstore.inventory", level="ERROR"):  # error is logged, not shown
            ok, _, _ = inv.adjust_stock(book_id, 4, "Recount")
        self.assertFalse(ok)
        self.assertEqual(self.raw("SELECT quantity_on_hand FROM inventory"), [(5,)])

    def test_book_without_inventory_row_from_another_module(self):
        conn = sqlite3.connect(self.db_path)
        conn.execute("INSERT INTO books (isbn, title) VALUES (?, 'Catalog only');", (OTHER_13[2],))
        conn.commit()
        conn.close()
        book = inv.list_books()[2][0]
        self.assertEqual((book["quantity"], book["availability"]), (0, "Out of stock"))
        self.assertEqual(inv.adjust_stock(book["book_id"], 4, "First delivery")[2], 4)


class TestSecurity(InventoryTestBase):
    def test_must_be_signed_in(self):
        _, _, book_id = self.add()
        signed_out()
        self.assertFalse(self.add(isbn=VALID_10)[0])
        self.assertFalse(inv.update_book(book_id, VALID_13, "T", "A", "1", 0)[0])
        self.assertFalse(inv.deactivate_book(book_id)[0])
        self.assertFalse(inv.adjust_stock(book_id, 1, "x")[0])
        self.assertFalse(inv.list_books()[0])
        self.assertFalse(inv.get_book(book_id)[0])

    def test_staff_permissions(self):
        _, _, book_id = self.add()
        self.login("staff")
        self.assertTrue(self.add(isbn=VALID_10, title="Staff Added")[0])
        self.assertTrue(inv.update_book(book_id, VALID_13, "Edited", "A", "1.00", 0)[0])
        self.assertTrue(inv.adjust_stock(book_id, 1, "Recount")[0])
        with self.assertLogs("bookstore.inventory", level="WARNING"):  # denied attempt is logged
            ok, msg, _ = inv.deactivate_book(book_id)
        self.assertFalse(ok)
        self.assertIn("permission", msg)
        self.assertTrue(inv.get_book(book_id)[2]["active"])

    def test_sql_injection_is_stored_as_plain_text(self):
        payload = "Robert'); DROP TABLE books;--"
        ok, _, book_id = self.add(title=payload, author="' OR '1'='1")
        self.assertTrue(ok)
        self.assertEqual(inv.get_book(book_id)[2]["title"], payload)
        self.assertEqual(self.raw("SELECT COUNT(*) FROM books"), [(1,)])

    def test_filter_injection_and_wildcards(self):
        self.add()
        self.add(isbn=VALID_10, title="100% Pure", author="Someone")
        self.assertEqual(len(inv.list_books("' OR '1'='1")[2]), 0)
        self.assertEqual([b["title"] for b in inv.list_books("%")[2]], ["100% Pure"])
        self.assertEqual(len(inv.list_books("_")[2]), 0)

    def test_filter_partial_matches(self):
        self.add()
        self.assertEqual(len(inv.list_books("java")[2]), 1)
        self.assertEqual(len(inv.list_books("bloch")[2]), 1)
        self.assertEqual(len(inv.list_books("978-0-13")[2]), 1)
        self.assertEqual(len(inv.list_books("tolkien")[2]), 0)

    def test_database_errors_return_safe_message(self):
        self.add()
        database.DB_NAME = os.path.join(tempfile.gettempdir(), "no_such_dir_x", "x.db")
        with self.assertLogs("bookstore.inventory", level="ERROR"):  # details go to the log only
            ok, msg, _ = inv.list_books()
        self.assertFalse(ok)
        self.assertNotIn("sqlite", msg.lower())
        self.assertNotIn("Traceback", msg)


class TestDatabaseStartup(unittest.TestCase):
    """The app runs initialize_db() on every launch; it must work on an existing database."""

    def test_initialize_twice_and_login(self):
        fd, path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        orig = database.DB_NAME
        database.DB_NAME = path
        try:
            database.initialize_db()
            database.initialize_db()  # second launch
            database.initialize_db()  # third launch
            conn = sqlite3.connect(path)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM users").fetchone(), (1,))
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM roles").fetchone(), (2,))
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM inventory_statuses").fetchone(), (4,))
            conn.close()
            ok, role, _ = auth_service.authenticate("admin", "admin123")
            self.assertEqual((ok, role), (True, "owner"))
        finally:
            signed_out()
            database.DB_NAME = orig
            os.remove(path)

    def test_schema_found_regardless_of_working_directory(self):
        self.assertTrue(os.path.isabs(database.SCHEMA_FILE))
        self.assertTrue(os.path.exists(database.SCHEMA_FILE))
        self.assertTrue(os.path.isabs(database.DB_NAME))


if __name__ == "__main__":
    unittest.main(verbosity=2)
