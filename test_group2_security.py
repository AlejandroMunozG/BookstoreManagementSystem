"""
Bookstore Management System
Module: test_group2_security.py
Author: Alejandro Munoz Garcia (Scrum Master)
Sprint: Sprint 2 (October 20–November 2, 2026)
Tasks:
  - S2-T01 (EP-03): Roles & Server-Side Authorization
  - S2-T06 (EP-14): Audit Logging
  - S2-T07 (EP-14): Backup & Restore Procedures
Run: python -m unittest test_group2_security -v
"""

import gc
import os
import tempfile
import unittest

import audit_service
import auth_service
import backup_service
import database
import inventory_service
import sales_service
import special_order_service
import supplier_order_service
import supplier_service


class Group2SecurityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.orig_db = database.DB_NAME
        self.orig_backup_env = os.environ.get("BOOKSTORE_BACKUP_DIR")
        database.DB_NAME = os.path.join(self.tmp.name, "test_group2.db")
        os.environ["BOOKSTORE_BACKUP_DIR"] = os.path.join(self.tmp.name, "backups")
        auth_service.logout()
        database.initialize_db()

    def tearDown(self):
        auth_service.logout()
        database.DB_NAME = self.orig_db
        if self.orig_backup_env is None:
            os.environ.pop("BOOKSTORE_BACKUP_DIR", None)
        else:
            os.environ["BOOKSTORE_BACKUP_DIR"] = self.orig_backup_env
        gc.collect()  # Release any pending SQLite handles on Windows before temp cleanup
        self.tmp.cleanup()

    def login_owner(self):
        ok, role, msg = auth_service.authenticate("admin", "admin123")
        self.assertTrue(ok, msg)
        self.assertEqual(role, "owner")

    # ------------------------------------------------------------------ S2-T01: Roles & Authorization
    def test_s2_t01_owner_vs_staff_permissions_and_violation_logging(self):
        self.login_owner()
        # Owner creates a staff user
        ok, msg, staff_uid = auth_service.create_user(
            "cashier1", "cashier1@bookstore.com", "staffpass123", "staff"
        )
        self.assertTrue(ok, msg)
        self.assertIsNotNone(staff_uid)

        # Sign in as staff
        auth_service.logout()
        ok, role, msg = auth_service.authenticate("cashier1", "staffpass123")
        self.assertTrue(ok, msg)
        self.assertEqual(role, "staff")

        # Staff allowed actions: search, sales, inventory add/view, special orders
        self.assertTrue(auth_service.authorize_action("catalog.search")[0])
        self.assertTrue(auth_service.authorize_action("sales.process")[0])
        self.assertTrue(auth_service.authorize_action("inventory.edit")[0])
        self.assertTrue(auth_service.authorize_action("special_orders.use")[0])

        # Staff denied actions: user management, role management, audit logs, backups, reports
        for denied_perm in (
            "users.manage",
            "roles.manage",
            "audit.view",
            "backup.manage",
            "reports.inventory",
            "reports.orders",
            "inventory.deactivate",
        ):
            allowed, err = auth_service.authorize_action(denied_perm)
            self.assertFalse(allowed)
            self.assertIn("Access denied", err)

        # Staff cannot call list_users or create_backup on server side
        self.assertFalse(auth_service.list_users()[0])
        self.assertFalse(backup_service.create_backup()[0])

        # Switch back to owner and confirm access violations were logged
        auth_service.logout()
        self.login_owner()
        ok, _, logs = audit_service.list_audit_logs(category_filter="ACCESS_DENIED")
        self.assertTrue(ok)
        self.assertGreaterEqual(len(logs), 7)
        self.assertTrue(any(r["actor_username"] == "cashier1" for r in logs))

    def test_s2_t01_role_change_takes_effect_on_next_session_and_protects_last_owner(self):
        self.login_owner()
        # Cannot demote or deactivate the sole active owner
        self.assertFalse(auth_service.update_user_role(1, "staff")[0])
        self.assertFalse(auth_service.set_user_active(1, False)[0])

        # Create staff user and sign them in
        _, _, staff_id = auth_service.create_user(
            "emp_bob", "bob@bookstore.com", "bobpass123", "staff"
        )
        auth_service.logout()
        auth_service.authenticate("emp_bob", "bobpass123")
        self.assertEqual(auth_service.get_current_user()["role"], "staff")

        # Owner promotes emp_bob in DB; takes effect on next authenticated session (EP-03 Criterion 5)
        auth_service.logout()
        self.login_owner()
        ok, msg = auth_service.update_user_role(staff_id, "owner")
        self.assertTrue(ok, msg)

        auth_service.logout()
        ok, new_role, _ = auth_service.authenticate("emp_bob", "bobpass123")
        self.assertTrue(ok)
        self.assertEqual(new_role, "owner")
        self.assertTrue(auth_service.authorize_action("backup.manage")[0])

    # ------------------------------------------------------------------ S2-T06: Audit Logging
    def test_s2_t06_audit_logs_cover_all_required_events_and_redact_passwords(self):
        # 1. Failed login (must not log plaintext password)
        secret_attempt = "MySuperSecretPass999!"
        auth_service.authenticate("admin", secret_attempt)

        # 2. Successful login
        self.login_owner()

        # 3. Inventory addition & adjustment
        ok, msg, book_id = inventory_service.add_book(
            "978-0-13-468599-1", "Effective Java", "Joshua Bloch", "45.00", quantity=10, reorder_level=2
        )
        self.assertTrue(ok, msg)
        ok, msg, _ = inventory_service.adjust_stock(book_id, 5, "Restock shipment")
        self.assertTrue(ok, msg)

        # 4. Sales transaction
        ok, msg, receipt = sales_service.create_sale("Alice Reader", [(book_id, 2)])
        self.assertTrue(ok, msg)

        # 5. Supplier & Supplier Order status change
        ok, msg, sup_id = supplier_service.add_supplier("Pearson Press", "orders@pearson.test", "555-123-4567")
        self.assertTrue(ok, msg)
        ok, msg, ord_id = supplier_order_service.create_order(
            sup_id, "2026-12-31", [{"book_id": book_id, "quantity": 5, "unit_cost": "20.00"}]
        )
        self.assertTrue(ok, msg)
        ok, msg, _ = supplier_order_service.mark_ordered(ord_id)
        self.assertTrue(ok, msg)

        # 6. Special order creation & status change
        ok, msg, sp_id = special_order_service.create_special_order(
            "Carlos Client", "carlos@example.com", "555-987-6543", "Rare Algorithms", "Knuth", "", 1
        )
        self.assertTrue(ok, msg)
        ok, msg, _ = special_order_service.update_status(sp_id, "Ordered")
        self.assertTrue(ok, msg)

        # Verify all categories are present in audit_logs and no passwords appear
        ok, msg, all_logs = audit_service.list_audit_logs("All", "", limit=500)
        self.assertTrue(ok, msg)
        categories_found = {r["category"] for r in all_logs}
        for expected_cat in ("AUTH", "INVENTORY", "SALE", "ORDER"):
            self.assertIn(expected_cat, categories_found)

        # Verify password redaction
        serialized_logs = str(all_logs)
        self.assertNotIn(secret_attempt, serialized_logs)
        self.assertNotIn("admin123", serialized_logs)

    # ------------------------------------------------------------------ S2-T07: Backup & Restore
    def test_s2_t07_backup_verify_tamper_detection_and_restore_recreates_data(self):
        self.login_owner()
        ok, msg, book_id = inventory_service.add_book(
            "978-0-13-468599-1", "Effective Java", "Joshua Bloch", "45.00", quantity=10, reorder_level=2
        )
        self.assertTrue(ok, msg)

        # 1. Create backup
        ok, msg, backup_info = backup_service.create_backup("pre_change_test")
        self.assertTrue(ok, msg)
        backup_path = backup_info["path"]
        self.assertTrue(os.path.isfile(backup_path))
        self.assertTrue(os.path.isfile(backup_path + ".sha256"))

        # 2. Verify backup passes integrity check
        ok, msg, meta = backup_service.verify_backup(backup_path)
        self.assertTrue(ok, msg)
        self.assertEqual(meta["counts"]["books"], 1)

        # 3. Modify live database after backup (add a second book and change stock)
        ok, msg, book2_id = inventory_service.add_book(
            "0306406152", "Temporary Book", "Temp Author", "15.00", quantity=3, reorder_level=1
        )
        self.assertTrue(ok, msg)
        self.assertEqual(len(inventory_service.list_books()[2]), 2)

        # 4. Restore from the backup and confirm the database matches the backup state (1 book, qty 10)
        ok, msg, _ = backup_service.restore_backup(backup_path)
        self.assertTrue(ok, msg)

        books_after_restore = inventory_service.list_books()[2]
        self.assertEqual(len(books_after_restore), 1)
        self.assertEqual(books_after_restore[0]["title"], "Effective Java")
        self.assertEqual(books_after_restore[0]["quantity"], 10)

        # 5. Tamper with checksum and confirm verify_backup blocks corrupted restore
        with open(backup_path + ".sha256", "w", encoding="utf-8") as f:
            f.write("0" * 64 + "  tampered.db\n")
        ok, msg, _ = backup_service.verify_backup(backup_path)
        self.assertFalse(ok)
        self.assertIn("checksum mismatch", msg.lower())


if __name__ == "__main__":
    unittest.main(verbosity=2)