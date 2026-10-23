-- SQLite 3.38+ compatible bookstore schema
-- Safe to run on every start: every object uses IF NOT EXISTS and seed rows use INSERT OR IGNORE.
-- Bookstore Management System: proposed consolidated schema
-- SQLite 3.38+; review with Sprint team before replacing shared schema.
PRAGMA foreign_keys = ON;
BEGIN;
CREATE TABLE IF NOT EXISTS roles (role_id INTEGER PRIMARY KEY, role_name VARCHAR(80) NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS permissions (permission_id INTEGER PRIMARY KEY, permission_code VARCHAR(100) NOT NULL UNIQUE, description TEXT);
CREATE TABLE IF NOT EXISTS role_permissions (role_id INTEGER NOT NULL REFERENCES roles(role_id) ON DELETE CASCADE, permission_id INTEGER NOT NULL REFERENCES permissions(permission_id) ON DELETE CASCADE, PRIMARY KEY(role_id,permission_id));
CREATE TABLE IF NOT EXISTS users (user_id INTEGER PRIMARY KEY, role_id INTEGER NOT NULL REFERENCES roles(role_id), username VARCHAR(100) NOT NULL UNIQUE, email VARCHAR(255) NOT NULL UNIQUE, password_hash TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS user_permissions (user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE, permission_id INTEGER NOT NULL REFERENCES permissions(permission_id) ON DELETE CASCADE, allowed INTEGER NOT NULL DEFAULT 1, PRIMARY KEY(user_id,permission_id));
CREATE TABLE IF NOT EXISTS authors (author_id INTEGER PRIMARY KEY, author_name VARCHAR(200) NOT NULL);
CREATE TABLE IF NOT EXISTS genres (genre_id INTEGER PRIMARY KEY, genre_name VARCHAR(100) NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS books (book_id INTEGER PRIMARY KEY, isbn VARCHAR(13) NOT NULL UNIQUE CHECK (length(isbn) IN (10,13) AND isbn NOT GLOB '*[^0-9]*'), title VARCHAR(300) NOT NULL, publication_date DATE, description TEXT);
CREATE TABLE IF NOT EXISTS book_authors (book_id INTEGER NOT NULL REFERENCES books(book_id) ON DELETE CASCADE, author_id INTEGER NOT NULL REFERENCES authors(author_id), PRIMARY KEY(book_id,author_id));
CREATE TABLE IF NOT EXISTS book_genres (book_id INTEGER NOT NULL REFERENCES books(book_id) ON DELETE CASCADE, genre_id INTEGER NOT NULL REFERENCES genres(genre_id), PRIMARY KEY(book_id,genre_id));
CREATE TABLE IF NOT EXISTS suppliers (supplier_id INTEGER PRIMARY KEY, supplier_name VARCHAR(200) NOT NULL, contact_email VARCHAR(255), phone VARCHAR(40), active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS supplier_pricing (supplier_price_id INTEGER PRIMARY KEY, supplier_id INTEGER NOT NULL REFERENCES suppliers(supplier_id), book_id INTEGER NOT NULL REFERENCES books(book_id), unit_cost NUMERIC NOT NULL CHECK(unit_cost >= 0), effective_from DATE NOT NULL DEFAULT CURRENT_DATE, effective_to DATE, CHECK(effective_to IS NULL OR effective_to >= effective_from), UNIQUE(supplier_id,book_id,effective_from));
CREATE TABLE IF NOT EXISTS customer_pricing (customer_price_id INTEGER PRIMARY KEY, book_id INTEGER NOT NULL REFERENCES books(book_id), sale_price NUMERIC NOT NULL CHECK(sale_price >= 0), effective_from DATE NOT NULL DEFAULT CURRENT_DATE, effective_to DATE, CHECK(effective_to IS NULL OR effective_to >= effective_from), UNIQUE(book_id,effective_from));
CREATE TABLE IF NOT EXISTS inventory_statuses (inventory_status_id INTEGER PRIMARY KEY, status_name VARCHAR(80) NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS inventory (inventory_id INTEGER PRIMARY KEY, book_id INTEGER NOT NULL UNIQUE REFERENCES books(book_id), supplier_price_id INTEGER REFERENCES supplier_pricing(supplier_price_id), customer_price_id INTEGER REFERENCES customer_pricing(customer_price_id), inventory_status_id INTEGER NOT NULL REFERENCES inventory_statuses(inventory_status_id), quantity_on_hand INTEGER NOT NULL DEFAULT 0 CHECK(quantity_on_hand >= 0), reorder_level INTEGER NOT NULL DEFAULT 0 CHECK(reorder_level >= 0), last_updated TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS customers (customer_id INTEGER PRIMARY KEY, customer_name VARCHAR(200) NOT NULL, email VARCHAR(255) UNIQUE, phone VARCHAR(40));
CREATE TABLE IF NOT EXISTS customer_orders (customer_order_id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL REFERENCES customers(customer_id), order_date TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, order_status VARCHAR(30) NOT NULL DEFAULT 'pending');
CREATE TABLE IF NOT EXISTS customer_order_items (customer_order_item_id INTEGER PRIMARY KEY, customer_order_id INTEGER NOT NULL REFERENCES customer_orders(customer_order_id) ON DELETE CASCADE, book_id INTEGER NOT NULL REFERENCES books(book_id), quantity INTEGER NOT NULL CHECK(quantity > 0), unit_sale_price NUMERIC NOT NULL CHECK(unit_sale_price >= 0));
CREATE TABLE IF NOT EXISTS supplier_orders (supplier_order_id INTEGER PRIMARY KEY, supplier_id INTEGER NOT NULL REFERENCES suppliers(supplier_id), ordered_by INTEGER REFERENCES users(user_id), order_date DATE NOT NULL DEFAULT CURRENT_DATE, expected_date DATE, received_date DATE, status VARCHAR(30) NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','ordered','shipped','partially_received','received','cancelled')), CHECK(expected_date IS NULL OR expected_date >= order_date));
CREATE TABLE IF NOT EXISTS supplier_order_items (supplier_order_item_id INTEGER PRIMARY KEY, supplier_order_id INTEGER NOT NULL REFERENCES supplier_orders(supplier_order_id) ON DELETE CASCADE, book_id INTEGER NOT NULL REFERENCES books(book_id), quantity_ordered INTEGER NOT NULL CHECK(quantity_ordered > 0), quantity_received INTEGER NOT NULL DEFAULT 0 CHECK(quantity_received >= 0 AND quantity_received <= quantity_ordered), unit_cost NUMERIC NOT NULL CHECK(unit_cost >= 0), UNIQUE(supplier_order_id,book_id));
CREATE TABLE IF NOT EXISTS supplier_change_log (log_id INTEGER PRIMARY KEY, supplier_id INTEGER NOT NULL, changed_by INTEGER REFERENCES users(user_id), changed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, action VARCHAR(20) NOT NULL CHECK(action IN ('INSERT','UPDATE','DELETE')), old_data TEXT, new_data TEXT);


CREATE TRIGGER IF NOT EXISTS suppliers_audit_insert AFTER INSERT ON suppliers BEGIN
 INSERT INTO supplier_change_log(supplier_id,action,new_data) VALUES (NEW.supplier_id,'INSERT',json_object('supplier_name',NEW.supplier_name,'contact_email',NEW.contact_email,'phone',NEW.phone,'active',NEW.active)); END;
CREATE TRIGGER IF NOT EXISTS suppliers_audit_update AFTER UPDATE ON suppliers BEGIN
 INSERT INTO supplier_change_log(supplier_id,action,old_data,new_data) VALUES (NEW.supplier_id,'UPDATE',json_object('supplier_name',OLD.supplier_name,'contact_email',OLD.contact_email,'phone',OLD.phone,'active',OLD.active),json_object('supplier_name',NEW.supplier_name,'contact_email',NEW.contact_email,'phone',NEW.phone,'active',NEW.active)); END;
CREATE TRIGGER IF NOT EXISTS suppliers_audit_delete AFTER DELETE ON suppliers BEGIN
 INSERT INTO supplier_change_log(supplier_id,action,old_data) VALUES (OLD.supplier_id,'DELETE',json_object('supplier_name',OLD.supplier_name,'contact_email',OLD.contact_email,'phone',OLD.phone,'active',OLD.active)); END;
CREATE INDEX IF NOT EXISTS idx_books_title ON books(title);
CREATE INDEX IF NOT EXISTS idx_authors_name ON authors(author_name);
CREATE INDEX IF NOT EXISTS idx_supplier_orders_supplier_status ON supplier_orders(supplier_id,status);
CREATE INDEX IF NOT EXISTS idx_supplier_orders_expected ON supplier_orders(expected_date);
CREATE INDEX IF NOT EXISTS idx_supplier_change_log_supplier_time ON supplier_change_log(supplier_id,changed_at DESC);
CREATE INDEX IF NOT EXISTS idx_supplier_pricing_book ON supplier_pricing(book_id);
CREATE INDEX IF NOT EXISTS idx_customer_pricing_book ON customer_pricing(book_id);
INSERT OR IGNORE INTO inventory_statuses(status_name) VALUES ('in_stock'),('low_stock'),('out_of_stock'),('discontinued');

-- Customer special orders: requested titles, including books not yet in catalog.
CREATE TABLE IF NOT EXISTS customer_special_orders (
 special_order_id INTEGER PRIMARY KEY,
 customer_id INTEGER NOT NULL REFERENCES customers(customer_id) ON DELETE RESTRICT,
 requested_by INTEGER REFERENCES users(user_id) ON DELETE SET NULL,
 request_date TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 needed_by_date TEXT,
 status TEXT NOT NULL DEFAULT 'requested' CHECK(status IN ('requested','ordered','partially_received','ready_for_pickup','completed','cancelled')),
 notes TEXT,
 completed_at TEXT,
 CHECK(completed_at IS NULL OR status = 'completed')
);
CREATE TABLE IF NOT EXISTS customer_special_order_items (
 special_order_item_id INTEGER PRIMARY KEY,
 special_order_id INTEGER NOT NULL REFERENCES customer_special_orders(special_order_id) ON DELETE RESTRICT,
 book_id INTEGER REFERENCES books(book_id) ON DELETE RESTRICT,
 requested_title TEXT NOT NULL CHECK(length(trim(requested_title)) > 0),
 requested_author TEXT,
 requested_isbn TEXT CHECK(requested_isbn IS NULL OR (length(requested_isbn) IN (10,13) AND requested_isbn NOT GLOB '*[^0-9]*')),
 quantity_requested INTEGER NOT NULL CHECK(quantity_requested > 0),
 quantity_received INTEGER NOT NULL DEFAULT 0 CHECK(quantity_received >= 0 AND quantity_received <= quantity_requested),
 quantity_fulfilled INTEGER NOT NULL DEFAULT 0 CHECK(quantity_fulfilled >= 0 AND quantity_fulfilled <= quantity_received),
 quoted_unit_price NUMERIC CHECK(quoted_unit_price >= 0),
 supplier_order_item_id INTEGER REFERENCES supplier_order_items(supplier_order_item_id) ON DELETE SET NULL,
 notes TEXT
);
CREATE INDEX IF NOT EXISTS idx_special_orders_customer ON customer_special_orders(customer_id,request_date);
CREATE INDEX IF NOT EXISTS idx_special_orders_status ON customer_special_orders(status);
CREATE INDEX IF NOT EXISTS idx_special_order_items_book ON customer_special_order_items(book_id);
CREATE INDEX IF NOT EXISTS idx_special_order_items_supplier_line ON customer_special_order_items(supplier_order_item_id);

-- Inventory stock audit trail (added by Joseph Owens for EP-04 / S1-T05).
-- Every quantity change records who made it, by how much, and why, in the same
-- transaction as the change to inventory.quantity_on_hand.
CREATE TABLE IF NOT EXISTS inventory_adjustments (
 adjustment_id INTEGER PRIMARY KEY,
 book_id INTEGER NOT NULL REFERENCES books(book_id) ON DELETE RESTRICT,
 adjusted_by INTEGER NOT NULL REFERENCES users(user_id),
 change_qty INTEGER NOT NULL CHECK(change_qty <> 0),
 reason TEXT NOT NULL CHECK(length(trim(reason)) > 0),
 adjusted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_inventory_adjustments_book ON inventory_adjustments(book_id, adjustment_id);

COMMIT;
-- NOTE: The audit trigger captures changes made to suppliers, but changed_by
-- requires application-level context or an authenticated-session trigger enhancement.
-- NOTE: A physical deletion of a supplier with dependent records is restricted.
-- NOTE: Application/service validation should ensure inventory pricing IDs refer
-- to the same book_id, and enforce non-overlapping effective pricing windows.
