"""S1-T07 Sales Transactions: atomic customer sales and inventory deduction."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import sqlite3
import auth_service
import database


def _role():
    user = auth_service.get_current_user() or {}
    return user.get('user_id'), str(user.get('role') or '').lower()


def list_available_books():
    uid, role = _role()
    if not uid or role not in ('owner', 'staff'):
        return False, 'Sign in as owner or staff.', []
    try:
        with database.get_connection() as conn:
            rows = conn.execute('''SELECT b.book_id, b.isbn, b.title, i.quantity_on_hand,
                (SELECT cp.sale_price FROM customer_pricing cp WHERE cp.book_id=b.book_id
                AND date(cp.effective_from)<=date('now')
                AND (cp.effective_to IS NULL OR date(cp.effective_to)>=date('now'))
                ORDER BY date(cp.effective_from) DESC, cp.customer_price_id DESC LIMIT 1) AS sale_price
                FROM books b JOIN inventory i ON i.book_id=b.book_id
                JOIN inventory_statuses st ON st.inventory_status_id=i.inventory_status_id
                WHERE st.status_name <> 'discontinued' ORDER BY b.title COLLATE NOCASE''').fetchall()
            return True, '', [dict(r) for r in rows]
    except sqlite3.Error:
        return False, 'Could not load the catalog.', []


def create_sale(customer_name, lines):
    """lines: iterable of (book_id, positive integer quantity). Return (ok, message, receipt)."""
    uid, role = _role()
    if not uid or role not in ('owner', 'staff'):
        return False, 'You do not have permission to record sales.', None
    name = str(customer_name or '').strip()
    if not name or len(name) > 200 or any(ord(c) < 32 for c in name):
        return False, 'Customer name is required (maximum 200 characters).', None
    try:
        entries = list(lines)
        if not entries or len(entries) > 100:
            return False, 'Add between 1 and 100 book lines.', None
        quantities = {}
        for bid, qty in entries:
            if isinstance(bid, bool) or isinstance(qty, bool):
                raise ValueError
            bid_text, qty_text = str(bid).strip(), str(qty).strip()
            if not bid_text.isdecimal() or not qty_text.isdecimal():
                raise ValueError
            bid, qty = int(bid_text), int(qty_text)
            if bid <= 0 or qty <= 0 or qty > 100000:
                raise ValueError
            quantities[bid] = quantities.get(bid, 0) + qty
            if quantities[bid] > 100000:
                raise ValueError
    except (TypeError, ValueError):
        return False, 'Book IDs and quantities must be positive whole numbers.', None

    conn = None
    try:
        conn = database.get_connection()
        conn.execute('BEGIN IMMEDIATE')
        priced = []
        for bid, qty in quantities.items():
            row = conn.execute('''SELECT b.title, i.quantity_on_hand, st.status_name,
                (SELECT cp.sale_price FROM customer_pricing cp WHERE cp.book_id=b.book_id
                AND date(cp.effective_from)<=date('now')
                AND (cp.effective_to IS NULL OR date(cp.effective_to)>=date('now'))
                ORDER BY date(cp.effective_from) DESC, cp.customer_price_id DESC LIMIT 1) AS price
                FROM books b JOIN inventory i ON i.book_id=b.book_id
                JOIN inventory_statuses st ON st.inventory_status_id=i.inventory_status_id
                WHERE b.book_id=?''', (bid,)).fetchone()
            if row is None or row['status_name'] == 'discontinued':
                raise ValueError(f'Book #{bid} is unavailable.')
            if row['quantity_on_hand'] < qty:
                raise ValueError(f'Insufficient stock for {row["title"]}.')
            if row['price'] is None:
                raise ValueError(f'No active customer price for {row["title"]}.')
            try:
                price = Decimal(str(row['price']))
                if not price.is_finite() or price < 0 or price.as_tuple().exponent < -2:
                    raise ValueError
                price = price.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
            except (InvalidOperation, ValueError):
                raise ValueError(f'Invalid customer price for {row["title"]}.')
            priced.append((bid, qty, price, row['title']))
        # Customer record is created only when sale can proceed; all changes are atomic.
        customer_id = conn.execute('INSERT INTO customers(customer_name) VALUES (?)', (name,)).lastrowid
        sale_id = conn.execute('''INSERT INTO customer_orders(customer_id, order_status)
            VALUES (?, 'completed')''', (customer_id,)).lastrowid
        receipt_lines = []
        total = Decimal('0.00')
        for bid, qty, price, title in priced:
            changed = conn.execute('''UPDATE inventory SET quantity_on_hand=quantity_on_hand-?,
                last_updated=CURRENT_TIMESTAMP WHERE book_id=? AND quantity_on_hand>=?''', (qty, bid, qty))
            if changed.rowcount != 1:
                raise ValueError(f'Stock changed during checkout for {title}.')
            inv = conn.execute('SELECT quantity_on_hand, reorder_level FROM inventory WHERE book_id=?', (bid,)).fetchone()
            status = 'out_of_stock' if inv['quantity_on_hand']==0 else ('low_stock' if inv['quantity_on_hand']<=inv['reorder_level'] else 'in_stock')
            conn.execute('''UPDATE inventory SET inventory_status_id=(SELECT inventory_status_id FROM inventory_statuses WHERE status_name=?) WHERE book_id=?''', (status, bid))
            conn.execute('''INSERT INTO customer_order_items(customer_order_id,book_id,quantity,unit_sale_price)
                VALUES (?,?,?,?)''', (sale_id,bid,qty,str(price)))
            conn.execute('''INSERT INTO inventory_adjustments(book_id,adjusted_by,change_qty,reason)
                VALUES (?,?,?,?)''', (bid,uid,-qty,f'Sale #{sale_id}'))
            subtotal = price * qty
            total += subtotal
            receipt_lines.append({'book_id':bid,'title':title,'quantity':qty,'unit_price':str(price),'subtotal':str(subtotal)})
        conn.commit()
        return True, f'Sale #{sale_id} completed.', {'sale_id':sale_id,'customer':name,'lines':receipt_lines,'total':str(total)}
    except ValueError as exc:
        if conn: conn.rollback()
        return False, str(exc), None
    except sqlite3.Error:
        if conn: conn.rollback()
        return False, 'Sale could not be saved. No changes were made.', None
    finally:
        if conn: conn.close()


def list_sales(limit=100):
    uid, role = _role()
    if not uid or role not in ('owner','staff'):
        return False, 'You do not have permission to view sales.', []
    try:
        with database.get_connection() as conn:
            rows=conn.execute('''SELECT o.customer_order_id AS sale_id, o.order_date, c.customer_name,
                o.order_status, COUNT(oi.customer_order_item_id) AS line_count,
                COALESCE(SUM(oi.quantity*oi.unit_sale_price),0) AS total
                FROM customer_orders o JOIN customers c ON c.customer_id=o.customer_id
                LEFT JOIN customer_order_items oi ON oi.customer_order_id=o.customer_order_id
                GROUP BY o.customer_order_id ORDER BY o.customer_order_id DESC LIMIT ?''', (min(max(int(limit),1),500),)).fetchall()
            return True,'',[dict(r) for r in rows]
    except (sqlite3.Error,ValueError,TypeError):
        return False,'Could not load sales history.',[]
