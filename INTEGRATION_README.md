# Sprint 1 combined project — integration candidate

Based on Alejandro's `BookstoreManagementSystem-master-2.zip`, with Joseph's inventory module already included and Adam's six supplied modules added.

## Dashboard integration
- Inventory Management: Joseph's existing `inventory_gui.open_inventory`.
- Book Search: Adam's `book_search_gui.open_book_search`.
- Supplier Management: Adam's `supplier_gui.open_suppliers`.
- Supplier Orders: Adam's `supplier_order_gui.open_supplier_orders`.

No existing schema, authentication, inventory, or validation module was overwritten. The dashboard's original combined Book Search & Sales placeholder was replaced with Book Search only; Sales Transactions (S1-T07) remains outside this package.

## Verification performed
- Python source compilation: passed.
- Joseph's `test_inventory.py`: 39/39 passed.
- Fresh temporary database initialized successfully, login succeeded, and Book Search, Supplier Management, and Supplier Orders returned successful empty-list results.
- GUI windows, write operations, receiving inventory, full permissions matrix, packaging and end-to-end interactions have NOT yet been independently tested.

## How to run
Install Python 3 with Tkinter, open a terminal in this folder, run `python main.py`. Do not upload a live `bookstore.db` containing real users or data to GitHub. The app creates the database on first run. The demo admin credentials in `database.py` must be changed before deployment or public sharing.

## Outstanding sprint work
- S1-T07 Sales Transactions implementation has not been provided in this package.
- Perform integrated GUI and database write-path testing, gather screenshots, and complete S1-T11/S1-T12 evidence.
- Consider replacing unsalted SHA-256 password hashing and hardcoded demo password before real use.
