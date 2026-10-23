"""
Unit tests for Task S1-T10 (EP-13)
Tests normal, invalid, boundary, and SQL injection inputs.
"""
import unittest
import os
import validators
import auth_service
import database


class TestValidationAndSecurity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        database.initialize_db()

    def test_isbn_validation(self):
        # Normal valid
        self.assertTrue(validators.validate_isbn("978-0-13-468599-1"))
        self.assertTrue(validators.validate_isbn("0471958697"))
        # Invalid check digit / length
        self.assertFalse(validators.validate_isbn("978-0-13-468599-0"))
        self.assertFalse(validators.validate_isbn("12345"))
        self.assertFalse(validators.validate_isbn("ABCDEFGHIJ"))

    def test_price_and_quantity_boundaries(self):
        # Valid boundaries
        self.assertTrue(validators.validate_non_negative_num("0.00"))
        self.assertTrue(validators.validate_non_negative_num("19.99"))
        self.assertTrue(validators.validate_positive_int("0"))
        self.assertTrue(validators.validate_positive_int("50"))
        # Invalid boundaries
        self.assertFalse(validators.validate_non_negative_num("-1.00"))
        self.assertFalse(validators.validate_positive_int("-5"))
        self.assertFalse(validators.validate_positive_int("3.14"))

    def test_currency_conversion(self):
        self.assertEqual(validators.dollars_to_cents("19.99"), 1999)
        self.assertEqual(validators.cents_to_dollars(1999), "$19.99")

    def test_sql_injection_defense(self):
        # SQL injection attempt should fail cleanly with generic message
        injection_user = "admin' OR '1'='1"
        injection_pass = "' OR '1'='1"
        success, role, msg = auth_service.authenticate(injection_user, injection_pass)
        self.assertFalse(success)
        self.assertEqual(msg, "Invalid username or password.")

    def test_security_logging(self):
        # Verify log file is created and contains audit events
        auth_service.authenticate("admin", "wrongpassword123")
        self.assertTrue(os.path.exists("security.log"))
        with open("security.log", "r") as f:
            content = f.read()
        self.assertIn("Failed login attempt for username: 'admin'", content)


if __name__ == "__main__":
    unittest.main()