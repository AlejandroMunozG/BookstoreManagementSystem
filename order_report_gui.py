"""Tkinter interface for Sprint 2 supplier/customer order reports (S2-T05)."""
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

import auth_service
import order_report_service as service
import special_order_service as special
from ui_widgets import FlatButton, entry_colors

BG="#f4f6f9"; CARD="white"; PRIMARY="#2b6cb0"; TEXT="#2d3748"; MUTED="#718096"; DANGER="#e53e3e"; FONT="Helvetica"
SUPPLIER_STATUSES=["All","Pending","Ordered","Shipped","Partially Received","Received","Cancelled"]


def open_order_reports(parent=None):
    root=tk.Toplevel(parent) if parent else tk.Tk(); OrderReportWindow(root); return root


class OrderReportWindow:
    def __init__(self,root):
        self.root=root; self.suppliers={}; root.title("Bookstore Management System - Order Reports"); root.geometry("1220x720"); root.minsize(1000,620); root.configure(bg=BG)
        self._header(); self._body(); self._load_suppliers(); self.refresh_supplier(); self.refresh_customer()

    def _header(self):
        h=tk.Frame(self.root,bg=PRIMARY,padx=20,pady=12); h.pack(fill="x"); tk.Label(h,text="Supplier & Customer Order Reports",bg=PRIMARY,fg="white",font=(FONT,14,"bold")).pack(side="left")
        u=auth_service.get_current_user() or {}; tk.Label(h,text=f"User: {u.get('username') or '-'}  |  Role: {(u.get('role') or '-').upper()}",bg=PRIMARY,fg="#bee3f8",font=(FONT,10)).pack(side="right")

    def _body(self):
        nb=ttk.Notebook(self.root); nb.pack(fill="both",expand=True,padx=14,pady=12); self.sup_tab=tk.Frame(nb,bg=CARD); self.cust_tab=tk.Frame(nb,bg=CARD); nb.add(self.sup_tab,text="Supplier Orders"); nb.add(self.cust_tab,text="Customer Special Orders"); self._supplier_tab(); self._customer_tab()

    def _entry(self,parent,var,width=12): return tk.Entry(parent,textvariable=var,width=width,relief="solid",bd=1,**entry_colors(fg=TEXT))

    def _supplier_tab(self):
        self.sup_tab.rowconfigure(1,weight=1); self.sup_tab.columnconfigure(0,weight=1); bar=tk.Frame(self.sup_tab,bg=CARD,padx=10,pady=10); bar.grid(row=0,column=0,sticky="ew")
        tk.Label(bar,text="Supplier",bg=CARD,fg=TEXT,font=(FONT,9,"bold")).pack(side="left"); self.sup_var=tk.StringVar(value="All"); self.sup_combo=ttk.Combobox(bar,textvariable=self.sup_var,state="readonly",width=22); self.sup_combo.pack(side="left",padx=4)
        tk.Label(bar,text="Status",bg=CARD,fg=TEXT,font=(FONT,9,"bold")).pack(side="left",padx=(8,0)); self.sup_status=tk.StringVar(value="All"); ttk.Combobox(bar,textvariable=self.sup_status,state="readonly",values=SUPPLIER_STATUSES,width=16).pack(side="left",padx=4)
        self.sup_start=tk.StringVar(); self.sup_end=tk.StringVar(); tk.Label(bar,text="Order Date From",bg=CARD,fg=TEXT).pack(side="left",padx=(8,2)); self._entry(bar,self.sup_start).pack(side="left"); tk.Label(bar,text="Order Date To",bg=CARD,fg=TEXT).pack(side="left",padx=(6,2)); self._entry(bar,self.sup_end).pack(side="left")
        FlatButton(bar,text="Run",command=self.refresh_supplier,bg="#4a5568",fg="white",font=(FONT,9,"bold")).pack(side="left",padx=6); FlatButton(bar,text="Export CSV",command=self.export_supplier,bg=PRIMARY,fg="white",font=(FONT,9,"bold")).pack(side="right")
        self.sup_tree=self._tree(self.sup_tab,1,("id","supplier","date","expected","received","status","qty","received_qty","total"),("#","Supplier","Order Date","Expected","Received","Status","Qty Ordered","Qty Received","Total"),(55,170,95,95,95,125,90,90,90))
        self.sup_summary=tk.Label(self.sup_tab,text="",bg=CARD,fg=TEXT,font=(FONT,10,"bold"),anchor="w"); self.sup_summary.grid(row=2,column=0,sticky="ew",padx=10,pady=(6,0)); self.sup_msg=tk.Label(self.sup_tab,text="",bg=CARD,fg=MUTED,font=(FONT,9),anchor="w"); self.sup_msg.grid(row=3,column=0,sticky="ew",padx=10,pady=(0,8))

    def _customer_tab(self):
        self.cust_tab.rowconfigure(1,weight=1); self.cust_tab.columnconfigure(0,weight=1); bar=tk.Frame(self.cust_tab,bg=CARD,padx=10,pady=10); bar.grid(row=0,column=0,sticky="ew")
        tk.Label(bar,text="Status",bg=CARD,fg=TEXT,font=(FONT,9,"bold")).pack(side="left"); self.cust_status=tk.StringVar(value="All"); ttk.Combobox(bar,textvariable=self.cust_status,state="readonly",values=["All"]+special.STATUS_ORDER,width=16).pack(side="left",padx=4)
        self.cust_start=tk.StringVar(); self.cust_end=tk.StringVar(); tk.Label(bar,text="Request Date From",bg=CARD,fg=TEXT).pack(side="left",padx=(8,2)); self._entry(bar,self.cust_start).pack(side="left"); tk.Label(bar,text="Request Date To",bg=CARD,fg=TEXT).pack(side="left",padx=(6,2)); self._entry(bar,self.cust_end).pack(side="left")
        FlatButton(bar,text="Run",command=self.refresh_customer,bg="#4a5568",fg="white",font=(FONT,9,"bold")).pack(side="left",padx=6); FlatButton(bar,text="Export CSV",command=self.export_customer,bg=PRIMARY,fg="white",font=(FONT,9,"bold")).pack(side="right")
        self.cust_tree=self._tree(self.cust_tab,1,("id","customer","date","needed","book","qty","received","fulfilled","status"),("#","Customer","Request Date","Needed By","Book","Qty","Received Qty","Fulfilled Qty","Status"),(55,145,130,95,220,55,65,65,110))
        self.cust_summary=tk.Label(self.cust_tab,text="",bg=CARD,fg=TEXT,font=(FONT,10,"bold"),anchor="w"); self.cust_summary.grid(row=2,column=0,sticky="ew",padx=10,pady=(6,0)); self.cust_msg=tk.Label(self.cust_tab,text="",bg=CARD,fg=MUTED,font=(FONT,9),anchor="w"); self.cust_msg.grid(row=3,column=0,sticky="ew",padx=10,pady=(0,8))

    def _tree(self,parent,row,cols,heads,widths):
        f=tk.Frame(parent,bg=CARD); f.grid(row=row,column=0,sticky="nsew",padx=10); f.rowconfigure(0,weight=1); f.columnconfigure(0,weight=1); t=ttk.Treeview(f,columns=cols,show="headings")
        for c,h,w in zip(cols,heads,widths): t.heading(c,text=h); t.column(c,width=w,anchor="w",stretch=c in ("supplier","customer","book"))
        vs=ttk.Scrollbar(f,orient="vertical",command=t.yview); hs=ttk.Scrollbar(f,orient="horizontal",command=t.xview); t.configure(yscrollcommand=vs.set,xscrollcommand=hs.set); t.grid(row=0,column=0,sticky="nsew"); vs.grid(row=0,column=1,sticky="ns"); hs.grid(row=1,column=0,sticky="ew"); return t

    def _load_suppliers(self):
        ok,msg,rows=service.list_suppliers(); names=["All"]; self.suppliers={}
        if ok:
            for r in rows: names.append(r["supplier_name"]); self.suppliers[r["supplier_name"]]=r["supplier_id"]
        self.sup_combo["values"]=names

    def _supplier_id(self): return self.suppliers.get(self.sup_var.get())
    def _supplier_status_value(self): return self.sup_status.get().lower().replace(" ","_")

    def refresh_supplier(self):
        ok,msg,r=service.supplier_order_report(self._supplier_id(),self._supplier_status_value(),self.sup_start.get(),self.sup_end.get())
        for x in self.sup_tree.get_children(): self.sup_tree.delete(x)
        if not ok: self.sup_summary.configure(text=""); self.sup_msg.configure(text=msg,fg=DANGER); return
        for a in r["rows"]: self.sup_tree.insert("","end",values=(a["supplier_order_id"],a["supplier_name"],a["order_date"],a["expected_date"],a["received_date"],a["status_label"],a["quantity_ordered"],a["quantity_received"],a["total"]))
        s=r["summary"]; self.sup_summary.configure(text=f"Orders: {s['orders']}   Qty ordered: {s['quantity_ordered']}   Qty received: {s['quantity_received']}   Total: ${s['total_cents']/100:,.2f}"); self.sup_msg.configure(text=msg,fg=MUTED)

    def refresh_customer(self):
        ok,msg,r=service.customer_order_report(self.cust_status.get(),self.cust_start.get(),self.cust_end.get())
        for x in self.cust_tree.get_children(): self.cust_tree.delete(x)
        if not ok: self.cust_summary.configure(text=""); self.cust_msg.configure(text=msg,fg=DANGER); return
        for a in r["rows"]: self.cust_tree.insert("","end",values=(a["special_order_id"],a["customer_name"],str(a["request_date"])[:19],a["needed_by_date"] or "",a["requested_title"],a["quantity_requested"],a["quantity_received"],a["quantity_fulfilled"],a["status_label"]))
        s=r["summary"]; self.cust_summary.configure(text=f"Orders: {s['orders']}   Qty requested: {s['quantity_requested']}   Received: {s['quantity_received']}   Fulfilled: {s['quantity_fulfilled']}"); self.cust_msg.configure(text=msg,fg=MUTED)

    def export_supplier(self):
        path=filedialog.asksaveasfilename(parent=self.root,title="Export Supplier Order Report",defaultextension=".csv",filetypes=[("CSV files","*.csv")]);
        if not path:return
        ok,msg,_=service.export_supplier_order_report(path,self._supplier_id(),self._supplier_status_value(),self.sup_start.get(),self.sup_end.get()); messagebox.showinfo("Order Report",msg,parent=self.root) if ok else messagebox.showerror("Order Report",msg,parent=self.root)

    def export_customer(self):
        path=filedialog.asksaveasfilename(parent=self.root,title="Export Customer Order Report",defaultextension=".csv",filetypes=[("CSV files","*.csv")]);
        if not path:return
        ok,msg,_=service.export_customer_order_report(path,self.cust_status.get(),self.cust_start.get(),self.cust_end.get()); messagebox.showinfo("Order Report",msg,parent=self.root) if ok else messagebox.showerror("Order Report",msg,parent=self.root)
