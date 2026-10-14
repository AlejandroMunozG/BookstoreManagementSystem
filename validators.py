"""
Bookstore Management System
Module: validators.py
Author: Alejandro Munoz Garcia (Scrum Master)
Sprint: Sprint 1 (October 6–19, 2026)
Description: Reusable validation functions for ISBNs, prices, quantities,
             and contact information across all modules.
"""

import re

# validates 10-digit or 13-digit ISBNs (ignores hyphens and spaces)
def validate_isbn(isbn: str) -> bool:
    if not isbn:
        return False

    # strips out the hyphens
    cleaned = isbn.replace("-","").replace(" ", "").strip()

    # checks 13 digit ISBN & that they're all digits
    if len(cleaned) == 13 and cleaned.isdigit():
        return True

    # checks 10 digit ISBN (checks if the first 9 are numbers and last can sometimes be a number or "X")
    if len(cleaned) == 10:
        first_9 = cleaned[:9]
        last_char = cleaned[:9].upper()
        if first_9.isdigit() and (last_char.isdigit() or last_char == "X"):
            return True

    return False

# checks that a price or cost is a valid number greater or equal to 0
def validate_non_negative_num(val) -> bool:
    try:
        num = float(val)
        return num >= 0
    except (ValueError, TypeError):
        return False

# checks that a stock quantity is a whole integer
def validate_positive_int(val) -> bool:
    try:
        num = int(val)
        return num >= 0
    except (ValueError, TypeError):
        return False

# converts a dollar string/float; for example, turns 19.99 to 1999
def dollars_to_cents(dollar_val) -> int:
    try:
        return int(round(float(dollar_val) * 100))
    except (ValueError, TypeError):
        return 0

# formats integer cents into a readibale string; for example, 1999 into '$19.99'
def cents_to_dollars(cents: int) -> str:
    return f"${cents / 100:.2f}"

# checks script is working
if __name__ == "__main__":
    print("Testing ISBN:", validate_isbn("978-0-13-468599-1"))  # Should print True
    print("Testing Bad ISBN:", validate_isbn("123"))            # Should print False
    print("Testing Price:", validate_non_negative_num("19.99")) # Should print True
    print("Testing Cents:", dollars_to_cents("19.99"))           # Should print 1999
    print('Testing Dollars:', cents_to_dollars(1999))