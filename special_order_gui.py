"""Tkinter interface for Sprint 2 customer special orders (S2-T02)."""
import tkinter as tk
from tkinter import ttk, messagebox
from datetime import date, timedelta

import auth_service
import special_order_service as service
from ui_widgets import FlatButton, entry_colors

BG="#f4f6f9"; CARD="white"; PRIMARY="#2b6cb0"; TEXT="#2d3748"; MUTED="#718096"; DANGER="#e53e3e"; SUCCESS="#2f855a"; FONT="Helvetica"


def open_special_orders(parent=None):
    root=tk.Toplevel(parent) if parent else tk.Tk()
    SpecialOrderWindow(root)
    return root


class SpecialOrderWindow:
    def __init__(self, root):
        self.root=root; self.selected_id=None
        root.title("Bookstore Management System - Customer Special Orders")
        root.geometry("1180x720"); root.minsize(1000,620); root.configure(bg=BG)
        self._style(); self._header(); self._body(); self._status_bar(); self.refresh()

    def _style(self):
        s=ttk.Style(self.root)
        try: s.theme_use("clam")
        except tk.TclError: pass
        s.configure("Treeview",font=(FONT,10),rowheight=26,background=CARD,fieldbackground=CARD,foreground=TEXT)
        s.configure("Treeview.Heading",font=(FONT,10,"bold"),background="#edf2f7",foreground=TEXT)

    def _header(self):
        h=tk.Frame(self.root,bg=PRIMARY,padx=20,pady=12); h.pack(fill="x")
        tk.Label(h,text="Customer Special Orders",font=(FONT,14,"bold"),bg=PRIMARY,fg="white").pack(side="left")
        u=auth_service.get_current_user() or {}
        tk.Label(h,text=f"User: {u.get('username') or '-'}  |  Role: {(u.get('role') or '-').upper()}",font=(FONT,10),bg=PRIMARY,fg="#bee3f8").pack(side="right")

    def _body(self):
        body=tk.Frame(self.root,bg=BG); body.pack(fill="both",expand=True,padx=14,pady=12)
        body.columnconfigure(0,weight=3); body.columnconfigure(1,weight=2,minsize=390); body.rowconfigure(0,weight=1)
        left=tk.Frame(body,bg=CARD,padx=12,pady=12,relief="ridge",bd=1); left.grid(row=0,column=0,sticky="nsew",padx=(0,10)); left.rowconfigure(1,weight=1); left.columnconfigure(0,weight=1)
        filters=tk.Frame(left,bg=CARD); filters.grid(row=0,column=0,sticky="ew",pady=(0,8))
        tk.Label(filters,text="Search",bg=CARD,fg=TEXT,font=(FONT,10,"bold")).pack(side="left")
        self.search_var=tk.StringVar(); e=tk.Entry(filters,textvariable=self.search_var,width=28,**entry_colors(fg=TEXT)); e.pack(side="left",padx=6,ipady=3); e.bind("<Return>",lambda _e:self.refresh())
        tk.Label(filters,text="Status",bg=CARD,fg=TEXT,font=(FONT,10,"bold")).pack(side="left",padx=(10,4))
        self.status_var=tk.StringVar(value="All"); combo=ttk.Combobox(filters,textvariable=self.status_var,state="readonly",width=15,values=["All"]+service.STATUS_ORDER); combo.pack(side="left"); combo.bind("<<ComboboxSelected>>",lambda _e:self.refresh())
        FlatButton(filters,text="Refresh",command=self.refresh,bg="#4a5568",fg="white",font=(FONT,9,"bold")).pack(side="right")
        cols=("id","customer","book","qty","request","needed","status")
        heads=("#","Customer","Requested Book","Qty","Request Date","Needed By","Status"); widths=(55,145,220,45,130,100,110)
        tf=tk.Frame(left,bg=CARD); tf.grid(row=1,column=0,sticky="nsew"); tf.rowconfigure(0,weight=1); tf.columnconfigure(0,weight=1)
        self.tree=ttk.Treeview(tf,columns=cols,show="headings",selectmode="browse")
        for c,h,w in zip(cols,heads,widths): self.tree.heading(c,text=h); self.tree.column(c,width=w,anchor="w",stretch=c in ("customer","book"))
        vs=ttk.Scrollbar(tf,orient="vertical",command=self.tree.yview); hs=ttk.Scrollbar(tf,orient="horizontal",command=self.tree.xview); self.tree.configure(yscrollcommand=vs.set,xscrollcommand=hs.set)
        self.tree.grid(row=0,column=0,sticky="nsew"); vs.grid(row=0,column=1,sticky="ns"); hs.grid(row=1,column=0,sticky="ew"); self.tree.bind("<<TreeviewSelect>>",self._select)
        self.count=tk.Label(left,text="",bg=CARD,fg=MUTED,font=(FONT,9),anchor="w"); self.count.grid(row=2,column=0,sticky="ew",pady=(5,0))

        right=tk.Frame(body,bg=CARD,padx=14,pady=12,relief="ridge",bd=1); right.grid(row=0,column=1,sticky="nsew"); right.columnconfigure(1,weight=1)
        tk.Label(right,text="New Special Order",font=(FONT,12,"bold"),bg=CARD,fg=TEXT).grid(row=0,column=0,columnspan=2,sticky="w",pady=(0,6))
        self.customer=self._entry(right,1,"Customer name"); self.email=self._entry(right,2,"Email"); self.phone=self._entry(right,3,"Phone"); self.title=self._entry(right,4,"Requested title"); self.author=self._entry(right,5,"Author"); self.isbn=self._entry(right,6,"ISBN (optional)"); self.qty=self._entry(right,7,"Quantity"); self.qty.insert(0,"1"); self.needed=self._entry(right,8,"Needed by"); self.needed.insert(0,(date.today()+timedelta(days=14)).isoformat())
        tk.Label(right,text="Notes",font=(FONT,10,"bold"),bg=CARD,fg=TEXT).grid(row=9,column=0,sticky="nw",pady=3); self.notes=tk.Text(right,height=3,width=28,relief="solid",bd=1); self.notes.grid(row=9,column=1,sticky="ew",pady=3)
        buttons=tk.Frame(right,bg=CARD); buttons.grid(row=10,column=0,columnspan=2,sticky="ew",pady=(8,8)); FlatButton(buttons,text="Create Order",command=self.create,bg=PRIMARY,fg="white",font=(FONT,10,"bold")).pack(side="left"); FlatButton(buttons,text="Clear",command=self.clear_form,bg="#edf2f7",fg=TEXT,font=(FONT,10,"bold")).pack(side="left",padx=6)
        ttk.Separator(right).grid(row=11,column=0,columnspan=2,sticky="ew",pady=8)
        tk.Label(right,text="Selected Order",font=(FONT,12,"bold"),bg=CARD,fg=TEXT).grid(row=12,column=0,columnspan=2,sticky="w")
        self.detail=tk.Label(right,text="Select an order to view customer contact and details.",justify="left",anchor="nw",wraplength=360,bg=CARD,fg=TEXT,font=(FONT,9)); self.detail.grid(row=13,column=0,columnspan=2,sticky="ew",pady=6)
        self.next_var=tk.StringVar(value="Ordered"); ttk.Combobox(right,textvariable=self.next_var,state="readonly",values=service.STATUS_ORDER[1:],width=18).grid(row=14,column=0,sticky="w")
        FlatButton(right,text="Update Status",command=self.update_status,bg=SUCCESS,fg="white",font=(FONT,9,"bold")).grid(row=14,column=1,sticky="e")

    def _entry(self,parent,row,label):
        tk.Label(parent,text=label,font=(FONT,10,"bold"),bg=CARD,fg=TEXT).grid(row=row,column=0,sticky="w",pady=3)
        e=tk.Entry(parent,relief="solid",bd=1,**entry_colors(fg=TEXT)); e.grid(row=row,column=1,sticky="ew",pady=3,ipady=3); return e

    def _status_bar(self):
        self.status=tk.Label(self.root,text="",bg="#edf2f7",fg=TEXT,anchor="w",padx=12,pady=5,font=(FONT,9)); self.status.pack(fill="x",side="bottom")

    def _set_status(self,msg,error=False): self.status.configure(text=msg,fg=DANGER if error else TEXT)

    def refresh(self):
        ok,msg,rows=service.list_special_orders(self.search_var.get() if hasattr(self,"search_var") else "",self.status_var.get() if hasattr(self,"status_var") else "All")
        if not ok: self._set_status(msg,True); return
        for x in self.tree.get_children(): self.tree.delete(x)
        for r in rows:
            self.tree.insert("", "end", iid=str(r["special_order_id"]), values=(r["special_order_id"],r["customer_name"],r["requested_title"],r["quantity_requested"],str(r["request_date"])[:10],r["needed_by_date"] or "",r["status_label"]))
        self.count.configure(text=f"{len(rows)} special order(s)"); self._set_status(msg)

    def _select(self,_e=None):
        sel=self.tree.selection()
        if not sel: return
        self.selected_id=int(sel[0]); ok,msg,d=service.get_special_order(self.selected_id)
        if not ok: self._set_status(msg,True); return
        contact=" | ".join(x for x in [d.get("email") or "",d.get("phone") or ""] if x)
        self.detail.configure(text=f"Order #{d['special_order_id']} — {d['status_label']}\nCustomer: {d['customer_name']}\nContact: {contact}\nBook: {d['requested_title']}\nAuthor: {d.get('requested_author') or '-'}\nISBN: {d.get('requested_isbn') or '-'}\nQuantity: {d['quantity_requested']}\nNeeded by: {d.get('needed_by_date') or '-'}")

    def clear_form(self):
        for e in (self.customer,self.email,self.phone,self.title,self.author,self.isbn,self.qty,self.needed): e.delete(0,"end")
        self.qty.insert(0,"1"); self.needed.insert(0,(date.today()+timedelta(days=14)).isoformat()); self.notes.delete("1.0","end")

    def create(self):
        ok,msg,oid=service.create_special_order(self.customer.get(),self.email.get(),self.phone.get(),self.title.get(),self.author.get(),self.isbn.get(),self.qty.get(),self.needed.get(),self.notes.get("1.0","end").strip())
        if not ok: messagebox.showerror("Special Order",msg,parent=self.root); self._set_status(msg,True); return
        self.clear_form(); self.refresh(); self._set_status(msg)
        if oid and self.tree.exists(str(oid)): self.tree.selection_set(str(oid)); self.tree.focus(str(oid)); self._select()

    def update_status(self):
        if not self.selected_id: messagebox.showinfo("Special Order","Select an order first.",parent=self.root); return
        ok,msg,_=service.update_status(self.selected_id,self.next_var.get())
        if not ok: messagebox.showerror("Special Order",msg,parent=self.root); self._set_status(msg,True); return
        self.refresh(); self._select(); self._set_status(msg)
