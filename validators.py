"""
Bookstore Management System
Module: validators.py
Author: Alejandro Munoz Garcia (Scrum Master)
Sprint: Sprint 1 (October 6–19, 2026)
Description: Reusable validation functions for ISBNs, prices, quantities,
             and contact information across all modules.
"""

import re


from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import math


def validate_isbn(isbn: str) -> bool:
    """Validate ISBN-10 and ISBN-13 including their check digits."""
    if not isinstance(isbn, str):
        return False
    cleaned = isbn.replace("-", "").replace(" ", "").strip().upper()
    if len(cleaned) == 10 and cleaned[:9].isascii() and cleaned[:9].isdigit() and (cleaned[-1] in "0123456789X"):
        total = sum((10-i) * int(ch) for i, ch in enumerate(cleaned[:9]))
        total += 10 if cleaned[-1] == "X" else int(cleaned[-1])
        return total % 11 == 0
    if len(cleaned) == 13 and cleaned.isascii() and cleaned.isdigit():
        return sum(int(ch) * (1 if i % 2 == 0 else 3) for i,ch in enumerate(cleaned)) % 10 == 0
    return False


def validate_non_negative_num(val) -> bool:
    try:
        num = Decimal(str(val).strip())
        return num.is_finite() and num >= 0
    except (InvalidOperation, ValueError, TypeError):
        return False


def validate_positive_int(val) -> bool:
    """Existing contract: non-negative whole numbers, including zero."""
    if isinstance(val, bool):
        return False
    try:
        value = Decimal(str(val).strip())
        return value.is_finite() and value >= 0 and value == value.to_integral_value()
    except (InvalidOperation, ValueError, TypeError):
        return False


def dollars_to_cents(dollar_val) -> int:
    if not validate_non_negative_num(dollar_val):
        raise ValueError("Enter a valid non-negative price.")
    value = Decimal(str(dollar_val).strip())
    return int((value * 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))


def cents_to_dollars(cents: int) -> str:
    return f"${cents / 100:.2f}"


if __name__ == "__main__":
    print("Testing ISBN:", validate_isbn("978-0-13-468599-1"))  # True
    print("Testing Bad ISBN:", validate_isbn("123"))            # False
    print("Testing Price:", validate_non_negative_num("19.99")) # True