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
VALID_10 = "0306406152"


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
        conn.execute("INSERT INTO users (user_id, username, password_hash, role) VALUES (1,'owner1','x','owner');")
        conn.execute("INSERT INTO users (user_id, username, password_hash, role) VALUES (2,'staff1','x','staff');")
        conn.commit()
        conn.close()
        self.login("owner")

    def tearDown(self):
        auth_service.current_session.update(user_id=None, username=None, role=None)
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


class TestCreate(InventoryTestBase):
    def test_add_valid_book_normalizes_and_logs_initial_stock(self):
        ok, msg, book_id = self.add()
        self.assertTrue(ok, msg)
        ok, _, book = inv.get_book(book_id)
        self.assertEqual(book["isbn"], VALID_13_CLEAN)
        self.assertEqual(book["price_cents"], 4599)
        self.assertEqual(book["quantity"], 5)
        self.assertEqual(book["availability"], "In stock")
        self.assertEqual(self.raw("SELECT change_qty, reason FROM inventory_adjustments"),
                         [(5, "Initial stock")])

    def test_add_with_zero_quantity_creates_no_adjustment(self):
        ok, _, book_id = self.add(quantity=0)
        self.assertTrue(ok)
        self.assertEqual(inv.get_book(book_id)[2]["availability"], "Out of stock")
        self.assertEqual(self.raw("SELECT COUNT(*) FROM inventory_adjustments"), [(0,)])

    def test_isbn10_with_x_check_digit_accepted(self):
        ok, msg, book_id = self.add(isbn=VALID_10_X)
        self.assertTrue(ok, msg)
        self.assertEqual(inv.get_book(book_id)[2]["isbn"], "080442957X")

    def test_duplicate_isbn_rejected_even_with_different_formatting(self):
        self.assertTrue(self.add()[0])
        ok, msg, _ = self.add(isbn=VALID_13_CLEAN, title="Other")
        self.assertFalse(ok)
        self.assertIn("already exists", msg)
        self.assertEqual(self.raw("SELECT COUNT(*) FROM books"), [(1,)])

    def test_invalid_isbns_rejected(self):
        for bad in ["", "   ", "123", "9780134685992", "0306406153", "97801346859AB",
                    "X306406152", "978013468599112"]:
            with self.subTest(isbn=bad):
                ok, _, _ = self.add(isbn=bad)
                self.assertFalse(ok)
        self.assertEqual(self.raw("SELECT COUNT(*) FROM books"), [(0,)])

    def test_required_text_fields(self):
        for field in ("title", "author"):
            for bad in ["", "   ", None, "a" * 256, "bad\x00text"]:
                with self.subTest(field=field, value=bad):
                    self.assertFalse(self.add(**{field: bad})[0])
        self.assertTrue(self.add(title="a" * 255)[0])  # boundary: max length accepted

    def test_text_is_trimmed(self):
        _, _, book_id = self.add(title="  Dune  ", author=" Frank Herbert ")
        book = inv.get_book(book_id)[2]
        self.assertEqual((book["title"], book["author"]), ("Dune", "Frank Herbert"))


class TestPriceAndQuantityBoundaries(InventoryTestBase):
    def test_price_boundaries(self):
        accepted = {"0": 0, "0.00": 0, "0.01": 1, "19.99": 1999, "$1,250.50": 125050,
                    "100000.00": inv.MAX_PRICE_CENTS}
        for i, (text, cents) in enumerate(accepted.items()):
            isbn = ["9780306406157", "0306406152", VALID_13, VALID_10_X,
                    "9780262033848", "9780201633610"][i]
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
        _, _, first = self.add()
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

    def test_low_stock_availability(self):
        _, _, book_id = self.add(quantity=2, reorder_level=2)
        self.assertEqual(inv.get_book(book_id)[2]["availability"], "Low stock")


class TestDeactivate(InventoryTestBase):
    def test_deactivate_hides_from_default_list_and_keeps_record(self):
        _, _, book_id = self.add()
        ok, msg, _ = inv.deactivate_book(book_id)
        self.assertTrue(ok, msg)
        self.assertEqual(inv.list_books()[2], [])
        listed = inv.list_books(include_inactive=True)[2]
        self.assertEqual(listed[0]["availability"], "Inactive")
        self.assertEqual(self.raw("SELECT COUNT(*) FROM books"), [(1,)])  # not deleted

    def test_deactivate_twice_and_reactivate(self):
        _, _, book_id = self.add()
        inv.deactivate_book(book_id)
        self.assertFalse(inv.deactivate_book(book_id)[0])
        self.assertTrue(inv.reactivate_book(book_id)[0])
        self.assertTrue(inv.get_book(book_id)[2]["active"])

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
        self.assertEqual(self.raw("SELECT quantity FROM books"), [(5,)])


class TestSecurity(InventoryTestBase):
    def test_must_be_signed_in(self):
        _, _, book_id = self.add()
        auth_service.current_session.update(user_id=None, username=None, role=None)  # signed out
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
