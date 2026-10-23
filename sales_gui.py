"""Tkinter point-of-sale interface for S1-T07."""
import tkinter as tk
from tkinter import ttk, messagebox
import sales_service

class SalesWindow:
    def __init__(self, parent=None):
        self.root = tk.Toplevel(parent) if parent is not None else tk.Tk()
        self.root.title('Bookstore Management System — Sales Transactions')
        self.root.geometry('900x650')
        self.cart = {}
        tk.Label(self.root, text='Sales Transactions', bg='#2b6cb0', fg='white', font=('Helvetica', 16, 'bold'), pady=14).pack(fill='x')
        panel = tk.Frame(self.root, padx=14, pady=12)
        panel.pack(fill='both', expand=True)
        tk.Label(panel, text='Customer name').grid(row=0,column=0,sticky='w')
        self.customer=tk.Entry(panel,width=40)
        self.customer.grid(row=0,column=1,sticky='ew',padx=8)
        tk.Label(panel,text='Available books').grid(row=1,column=0,sticky='w',pady=(14,3))
        self.books=ttk.Treeview(panel,columns=('id','title','stock','price'),show='headings',height=8)
        for c,w in [('id',60),('title',390),('stock',90),('price',100)]:
            self.books.heading(c,text=c.title()); self.books.column(c,width=w)
        self.books.grid(row=2,column=0,columnspan=3,sticky='nsew')
        actions=tk.Frame(panel)
        actions.grid(row=3,column=0,columnspan=3,sticky='w',pady=8)
        tk.Label(actions,text='Quantity:').pack(side='left')
        self.qty=tk.Entry(actions,width=7); self.qty.insert(0,'1'); self.qty.pack(side='left',padx=5)
        tk.Button(actions,text='Add to Cart',command=self.add).pack(side='left',padx=5)
        tk.Button(actions,text='Refresh Books',command=self.refresh).pack(side='left',padx=5)
        tk.Label(panel,text='Cart').grid(row=4,column=0,sticky='w',pady=(10,3))
        self.cart_view=ttk.Treeview(panel,columns=('title','quantity','price','subtotal'),show='headings',height=5)
        for c,w in [('title',390),('quantity',90),('price',100),('subtotal',100)]:
            self.cart_view.heading(c,text=c.title()); self.cart_view.column(c,width=w)
        self.cart_view.grid(row=5,column=0,columnspan=3,sticky='nsew')
        buttons=tk.Frame(panel); buttons.grid(row=6,column=0,columnspan=3,sticky='w',pady=10)
        tk.Button(buttons,text='Remove Selected',command=self.remove).pack(side='left',padx=4)
        tk.Button(buttons,text='Complete Sale',command=self.checkout,bg='#2f855a',fg='white').pack(side='left',padx=4)
        tk.Button(buttons,text='View Recent Sales',command=self.history).pack(side='left',padx=4)
        self.status=tk.Label(panel,text='',anchor='w'); self.status.grid(row=7,column=0,columnspan=3,sticky='ew')
        panel.columnconfigure(1,weight=1); panel.rowconfigure(2,weight=1); panel.rowconfigure(5,weight=1)
        self.catalog={}; self.refresh()

    def refresh(self):
        ok,msg,rows=sales_service.list_available_books()
        self.books.delete(*self.books.get_children()); self.catalog={}
        if not ok: self.status.config(text=msg,fg='red'); return
        for r in rows:
            self.catalog[r['book_id']]=r
            self.books.insert('', 'end', iid=str(r['book_id']),values=(r['book_id'],r['title'],r['quantity_on_hand'], 'Not set' if r['sale_price'] is None else f"${r['sale_price']:.2f}"))
        self.status.config(text=f'{len(rows)} books loaded',fg='#2f855a')

    def add(self):
        selected=self.books.selection()
        if not selected: messagebox.showwarning('Select book','Select a book first.',parent=self.root); return
        try:
            q=int(self.qty.get())
            if str(q)!=self.qty.get().strip() or q<=0: raise ValueError
        except ValueError: messagebox.showerror('Quantity','Enter a positive whole number.',parent=self.root); return
        bid=int(selected[0]); r=self.catalog[bid]
        if r['sale_price'] is None or self.cart.get(bid,0)+q>r['quantity_on_hand']:
            messagebox.showerror('Unavailable','Price missing or not enough stock.',parent=self.root); return
        self.cart[bid]=self.cart.get(bid,0)+q; self.draw_cart()

    def draw_cart(self):
        self.cart_view.delete(*self.cart_view.get_children())
        for bid,q in self.cart.items():
            r=self.catalog[bid]; price=float(r['sale_price'])
            self.cart_view.insert('','end',iid=str(bid),values=(r['title'],q,f'${price:.2f}',f'${q*price:.2f}'))

    def remove(self):
        for iid in self.cart_view.selection(): self.cart.pop(int(iid),None)
        self.draw_cart()

    def checkout(self):
        if not self.cart: messagebox.showwarning('Empty cart','Add a book first.',parent=self.root); return
        if not messagebox.askyesno('Confirm sale','Complete this sale and deduct stock?',parent=self.root): return
        ok,msg,receipt=sales_service.create_sale(self.customer.get(),list(self.cart.items()))
        self.status.config(text=msg,fg='#2f855a' if ok else 'red')
        if ok:
            messagebox.showinfo('Sale completed',f"Sale #{receipt['sale_id']}\nTotal: ${receipt['total']}",parent=self.root)
            self.cart.clear(); self.customer.delete(0,'end'); self.refresh(); self.draw_cart()
        else: messagebox.showerror('Sale not saved',msg,parent=self.root)

    def history(self):
        ok,msg,rows=sales_service.list_sales()
        if not ok: messagebox.showerror('Sales history',msg,parent=self.root); return
        win=tk.Toplevel(self.root); win.title('Recent Sales'); win.geometry('700x350')
        tree=ttk.Treeview(win,columns=('id','date','customer','items','total'),show='headings')
        for c in ('id','date','customer','items','total'): tree.heading(c,text=c.title())
        tree.pack(fill='both',expand=True)
        for r in rows: tree.insert('','end',values=(r['sale_id'],r['order_date'],r['customer_name'],r['line_count'],f"${r['total']:.2f}"))

def open_sales(parent=None):
    return SalesWindow(parent)
