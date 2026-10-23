"""S1-T11: repeatable integration/security checks on isolated temporary databases."""
import os
import tempfile
import unittest
from unittest.mock import patch
import database, auth_service, validators, book_search_service, supplier_service, supplier_order_service, sales_service

class Sprint1Integration(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.old_db=database.DB_NAME
        database.DB_NAME=os.path.join(self.tmp.name,'test.db')
        auth_service.logout()
        database.initialize_db()
    def tearDown(self):
        auth_service.logout()
        database.DB_NAME=self.old_db
        self.tmp.cleanup()
    def login(self):
        self.assertTrue(auth_service.authenticate('admin','admin123')[0])
    def test_login_invalid_and_logout(self):
        self.assertFalse(auth_service.authenticate('admin', 'incorrect')[0])
        self.assertIsNone(auth_service.get_current_user()['user_id'])
        self.login()
        self.assertTrue(auth_service.session_is_active())
        auth_service.logout()
        self.assertFalse(auth_service.session_is_active())
    def test_idle_timeout(self):
        self.login()
        with patch('auth_service.time.monotonic', return_value=10000):
            auth_service.current_session['last_activity']=10000-auth_service.SESSION_TIMEOUT_SECONDS-1
            self.assertFalse(auth_service.session_is_active())
            self.assertIsNone(auth_service.get_current_user()['user_id'])
    def test_isbn_checksums_and_price_rejection(self):
        self.assertTrue(validators.validate_isbn('0-8044-2957-X'))
        self.assertTrue(validators.validate_isbn('978-0-13-468599-1'))
        self.assertFalse(validators.validate_isbn('0-8044-2957-0'))
        self.assertFalse(validators.validate_isbn('978-0-13-468599-2'))
        self.assertEqual(validators.dollars_to_cents('1.235'),124)
        for bad in ('abc', '-1', 'NaN', 'Infinity'):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError): validators.dollars_to_cents(bad)
    def test_quantities_reject_fraction_and_nan(self):
        for bad in ('1.5', 'NaN', 'Infinity', True):
            self.assertFalse(validators.validate_positive_int(bad))
        self.assertTrue(validators.validate_positive_int(0))
    def test_database_duplicate_isbn_and_foreign_key(self):
        import sqlite3
        with database.get_connection() as c:
            c.execute("INSERT INTO books(isbn,title) VALUES (?,?)",('9780132350884','Clean Code'))
            with self.assertRaises(sqlite3.IntegrityError):
                c.execute("INSERT INTO books(isbn,title) VALUES (?,?)",('9780132350884','Duplicate'))
        with database.get_connection() as c:
            with self.assertRaises(sqlite3.IntegrityError):
                c.execute("INSERT INTO inventory(book_id,quantity_on_hand) VALUES (?,?)",(999999,1))
    def test_search_exact_partial_nomatch_injection(self):
        self.login()
        with database.get_connection() as c:
            c.execute("INSERT INTO books(isbn,title) VALUES (?,?)",('9780132350884','Clean Code'))
        for term,expected in [('Clean Code',1),('Clean',1),('nonexistentzz',0),("' OR 1=1 --",0)]:
            with self.subTest(term=term):
                ok,msg,rows=book_search_service.search_books(term,'title')
                self.assertTrue(ok,msg)
                self.assertEqual(len(rows),expected)
    def test_supplier_validation_duplicate_and_deactivate(self):
        self.login()
        ok,msg,sid=supplier_service.add_supplier('Acme Books','sales@acmebooks.test','555-555-1234')
        self.assertTrue(ok,msg)
        self.assertFalse(supplier_service.add_supplier('Acme Books','another@acmebooks.test')[0])
        self.assertFalse(supplier_service.add_supplier('', 'invalid')[0])
        self.assertTrue(supplier_service.deactivate_supplier(sid)[0])
    def test_services_reject_logged_out(self):
        self.assertFalse(book_search_service.search_books('book')[0])
        self.assertFalse(supplier_service.add_supplier('Acme')[0])
        self.assertFalse(supplier_order_service.list_orders()[0])
        self.assertFalse(sales_service.list_sales()[0])
    def test_expired_session_blocks_services(self):
        self.login()
        auth_service.current_session['last_activity']=-10000000
        self.assertFalse(book_search_service.search_books('book')[0])
        self.assertFalse(supplier_service.add_supplier('Acme')[0])
if __name__=='__main__': unittest.main()
