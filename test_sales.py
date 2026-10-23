import os, tempfile, unittest
import database, auth_service, sales_service
class SalesTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory(); database.DB_NAME=os.path.join(self.temp.name,'test.db');database.initialize_db();auth_service.authenticate('admin','admin123')
  with database.get_connection() as c:
   c.execute("INSERT INTO books(isbn,title) VALUES ('9780132350884','Clean Code')")
   self.bid=c.execute('SELECT book_id FROM books').fetchone()[0]
   c.execute("INSERT INTO customer_pricing(book_id,sale_price) VALUES (?,12.50)",(self.bid,))
   c.execute("INSERT INTO inventory(book_id,inventory_status_id,quantity_on_hand,reorder_level) VALUES (?,(SELECT inventory_status_id FROM inventory_statuses WHERE status_name='in_stock'),5,2)",(self.bid,))
 def tearDown(self): auth_service.logout();self.temp.cleanup()
 def stock(self):
  with database.get_connection() as c: return c.execute('SELECT quantity_on_hand FROM inventory WHERE book_id=?',(self.bid,)).fetchone()[0]
 def test_sale_deducts_stock_and_logs(self):
  ok,msg,receipt=sales_service.create_sale('Buyer',[(self.bid,2)]);self.assertTrue(ok,msg);self.assertEqual(receipt['total'],'25.00');self.assertEqual(self.stock(),3)
  with database.get_connection() as c:
   self.assertEqual(c.execute('SELECT COUNT(*) FROM customer_order_items').fetchone()[0],1)
   self.assertEqual(c.execute('SELECT change_qty FROM inventory_adjustments').fetchone()[0],-2)
 def test_insufficient_stock_rolls_back(self):
  ok,_,_=sales_service.create_sale('Buyer',[(self.bid,6)]);self.assertFalse(ok);self.assertEqual(self.stock(),5)
  with database.get_connection() as c: self.assertEqual(c.execute('SELECT COUNT(*) FROM customer_orders').fetchone()[0],0)
 def test_invalid_quantity(self): self.assertFalse(sales_service.create_sale('Buyer',[(self.bid,'1.5')])[0])
 def test_not_signed_in(self):
  auth_service.logout();self.assertFalse(sales_service.create_sale('Buyer',[(self.bid,1)])[0])
 def test_multiple_lines_aggregate(self):
  ok,msg,r=sales_service.create_sale('Buyer',[(self.bid,1),(self.bid,2)]);self.assertTrue(ok,msg);self.assertEqual(self.stock(),2);self.assertEqual(r['total'],'37.50')
 def test_history(self):
  sales_service.create_sale('Buyer',[(self.bid,1)]);ok,msg,rows=sales_service.list_sales();self.assertTrue(ok);self.assertEqual(len(rows),1)
 def test_catalog(self):
  ok,msg,rows=sales_service.list_available_books();self.assertTrue(ok);self.assertEqual(rows[0]['quantity_on_hand'],5)
if __name__=='__main__': unittest.main()
