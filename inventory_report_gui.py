"""Tkinter interface for Sprint 2 inventory reports (S2-T03)."""
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

import auth_service
import inventory_report_service as service
from ui_widgets import FlatButton

BG="#f4f6f9"; CARD="white"; PRIMARY="#2b6cb0"; TEXT="#2d3748"; MUTED="#718096"; DANGER="#e53e3e"; FONT="Helvetica"


def open_inventory_reports(parent=None):
    root=tk.Toplevel(parent) if parent else tk.Tk(); InventoryReportWindow(root); return root


class InventoryReportWindow:
    def __init__(self,root):
        self.root=root; root.title("Bookstore Management System - Inventory Reports"); root.geometry("1120x650"); root.minsize(900,560); root.configure(bg=BG)
        self._header(); self._body(); self.refresh()

    def _header(self):
        h=tk.Frame(self.root,bg=PRIMARY,padx=20,pady=12); h.pack(fill="x"); tk.Label(h,text="Inventory Reports",bg=PRIMARY,fg="white",font=(FONT,14,"bold")).pack(side="left")
        u=auth_service.get_current_user() or {}; tk.Label(h,text=f"User: {u.get('username') or '-'}  |  Role: {(u.get('role') or '-').upper()}",bg=PRIMARY,fg="#bee3f8",font=(FONT,10)).pack(side="right")

    def _body(self):
        card=tk.Frame(self.root,bg=CARD,padx=14,pady=12,relief="ridge",bd=1); card.pack(fill="both",expand=True,padx=14,pady=12); card.rowconfigure(1,weight=1); card.columnconfigure(0,weight=1)
        bar=tk.Frame(card,bg=CARD); bar.grid(row=0,column=0,sticky="ew",pady=(0,8)); tk.Label(bar,text="View",bg=CARD,fg=TEXT,font=(FONT,10,"bold")).pack(side="left")
        self.filter_var=tk.StringVar(value="All"); combo=ttk.Combobox(bar,textvariable=self.filter_var,state="readonly",values=service.FILTERS,width=18); combo.pack(side="left",padx=6); combo.bind("<<ComboboxSelected>>",lambda _e:self.refresh())
        FlatButton(bar,text="Refresh",command=self.refresh,bg="#4a5568",fg="white",font=(FONT,9,"bold")).pack(side="left")
        FlatButton(bar,text="Export CSV",command=self.export,bg=PRIMARY,fg="white",font=(FONT,9,"bold")).pack(side="right")
        cols=("isbn","title","author","price","qty","reorder","availability"); heads=("ISBN","Title","Author","Price","Qty","Reorder","Availability"); widths=(120,220,180,80,60,70,110)
        tf=tk.Frame(card,bg=CARD); tf.grid(row=1,column=0,sticky="nsew"); tf.rowconfigure(0,weight=1); tf.columnconfigure(0,weight=1)
        self.tree=ttk.Treeview(tf,columns=cols,show="headings")
        for c,h,w in zip(cols,heads,widths): self.tree.heading(c,text=h); self.tree.column(c,width=w,anchor="w",stretch=c in ("title","author"))
        vs=ttk.Scrollbar(tf,orient="vertical",command=self.tree.yview); hs=ttk.Scrollbar(tf,orient="horizontal",command=self.tree.xview); self.tree.configure(yscrollcommand=vs.set,xscrollcommand=hs.set); self.tree.grid(row=0,column=0,sticky="nsew"); vs.grid(row=0,column=1,sticky="ns"); hs.grid(row=1,column=0,sticky="ew")
        self.summary=tk.Label(card,text="",bg=CARD,fg=TEXT,font=(FONT,10,"bold"),anchor="w"); self.summary.grid(row=2,column=0,sticky="ew",pady=(8,0)); self.status=tk.Label(card,text="",bg=CARD,fg=MUTED,font=(FONT,9),anchor="w"); self.status.grid(row=3,column=0,sticky="ew")

    def refresh(self):
        ok,msg,r=service.get_inventory_report(self.filter_var.get())
        for x in self.tree.get_children(): self.tree.delete(x)
        if not ok: self.summary.configure(text=""); self.status.configure(text=msg,fg=DANGER); return
        for row in r["rows"]: self.tree.insert("","end",values=(row["isbn"],row["title"],row["author"],row["price"],row["quantity"],row["reorder_level"],row["availability"]))
        s=r["summary"]; self.summary.configure(text=f"Titles: {s['titles']}   Units: {s['units']}   Retail value: ${s['retail_value_cents']/100:,.2f}"); self.status.configure(text=msg,fg=MUTED)

    def export(self):
        path=filedialog.asksaveasfilename(parent=self.root,title="Export Inventory Report",defaultextension=".csv",filetypes=[("CSV files","*.csv")])
        if not path: return
        ok,msg,_=service.export_inventory_report(path,self.filter_var.get())
        if ok: messagebox.showinfo("Inventory Report",msg,parent=self.root)
        else: messagebox.showerror("Inventory Report",msg,parent=self.root)
