# S1-T07 Sales Transactions — integration notes

New files: `sales_service.py`, `sales_gui.py`, `test_sales.py`.
Updated file: `main.py` (added Sales Transactions dashboard button).

Features: owner/staff can view catalog and active customer prices, add books to a cart, record a named-customer sale, view recent sales. A completed sale creates customer order records, reduces inventory, updates stock status, and records inventory adjustments atomically. Rejects invalid quantities, unavailable books, missing prices, and insufficient stock.

Run: `python main.py` and choose **Sales Transactions**. Use a disposable demo database for screenshots and tests.

Automated tests: `python -m unittest test_sales test_inventory -v` (46 tests passing in this environment).

Important: This is a Sprint 1 implementation, not a payment processor. It does not charge credit cards, handle taxes, returns/refunds, discounts, or receipts for printing. The Tkinter UI has not been interactively exercised in this headless environment. Team should confirm acceptance criteria against Sprint 1 worksheet and perform manual GUI tests before submission.

The application currently seeds a known administrator password and uses unsalted SHA-256. Change credentials and strengthen password handling before deployment; do not use real customer information in demonstrations.
