"""
Bookstore Management System
Module: validators.py
Author: Alejandro Munoz Garcia (Scrum Master)
Sprint: Sprint 1 (October 6–19, 2026)
Description: Reusable validation functions for ISBNs, prices, quantities,
             and contact information across all modules.
"""

import re


def validate_isbn(isbn: str) -> bool:
    """Validates 10-digit or 13-digit ISBNs."""
    if not isbn:
        return False

    cleaned = isbn.replace("-", "").replace(" ", "").strip()

    # 13-digit ISBN must be numeric
    if len(cleaned) == 13 and cleaned.isdigit():
        return True

    # 10-digit ISBN: first 9 are numbers, 10th can be a number or 'X'
    if len(cleaned) == 10:
        first_9 = cleaned[:9]
        last_char = cleaned[9].upper()  # Fixed indexing here
        if first_9.isdigit() and (last_char.isdigit() or last_char == "X"):
            return True

    return False


def validate_non_negative_num(val) -> bool:
    """Checks that a price or cost is a valid number >= 0."""
    try:
        num = float(val)
        return num >= 0
    except (ValueError, TypeError):
        return False


def validate_positive_int(val) -> bool:
    """Checks that a stock quantity is a whole integer >= 0."""
    try:
        num = int(val)
        return num >= 0
    except (ValueError, TypeError):
        return False


def dollars_to_cents(dollar_val) -> int:
    try:
        return int(round(float(dollar_val) * 100))
    except (ValueError, TypeError):
        return 0


def cents_to_dollars(cents: int) -> str:
    return f"${cents / 100:.2f}"


if __name__ == "__main__":
    print("Testing ISBN:", validate_isbn("978-0-13-468599-1"))  # True
    print("Testing Bad ISBN:", validate_isbn("123"))            # False
    print("Testing Price:", validate_non_negative_num("19.99")) # True