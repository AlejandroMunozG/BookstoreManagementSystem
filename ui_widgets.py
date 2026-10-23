"""
Bookstore Management System
Module: ui_widgets.py
Author: Joseph Owens (Development Team)
Description: Shared widgets that look the same on macOS, Windows and Linux.

Why: on macOS, Tk's standard tk.Button ignores its background color and is
always drawn as a white native button. A button with white text (like Sign In
or Exit) therefore shows up blank. FlatButton is drawn with a Label, which
does honor colors on every platform, and behaves like a button: click,
hover, keyboard (Space/Return when focused), disabled state, configure(),
cget() and invoke().

Entry fields also follow macOS dark mode (black background) unless given
explicit colors; entry_colors() returns the options that keep them readable.
"""

import tkinter as tk

DISABLED_BG = "#cbd5e0"
DISABLED_FG = "#718096"


def entry_colors(fg="#1a202c", bg="white"):
    """Keyword options that keep a tk.Entry readable in macOS dark mode."""
    return {"bg": bg, "fg": fg, "insertbackground": fg,
            "highlightthickness": 1, "highlightbackground": "#a0aec0", "highlightcolor": "#2b6cb0"}


def _darken(color, widget, factor=0.85):
    """Hover color: the same color a little darker (works for names and #hex)."""
    try:
        r, g, b = (v // 257 for v in widget.winfo_rgb(color))
    except tk.TclError:
        return color
    return "#%02x%02x%02x" % (int(r * factor), int(g * factor), int(b * factor))


class FlatButton(tk.Label):
    def __init__(self, parent, text="", command=None, bg="#2b6cb0", fg="white",
                 activebackground=None, activeforeground=None,
                 disabledbackground=DISABLED_BG, disabledforeground=DISABLED_FG,
                 state="normal", cursor="hand2", padx=10, pady=4, **kw):
        if kw.get("relief") == "flat":
            kw.pop("relief")
        super().__init__(parent, text=text, bg=bg, fg=fg, padx=padx, pady=pady,
                         cursor=cursor, takefocus=1, **kw)
        self._command = command
        self._bg, self._fg = bg, fg
        self._abg = activebackground       # None = automatic (darker shade of bg)
        self._afg = activeforeground       # None = same as fg
        self._dbg, self._dfg = disabledbackground, disabledforeground
        self._cursor = cursor
        self._state = "normal"
        self._pressed = False
        self._apply_state(state)
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<KeyPress-space>", lambda e: self.invoke())
        self.bind("<KeyPress-Return>", lambda e: self.invoke())

    # ---- appearance
    def _paint(self, bg, fg):
        tk.Label.configure(self, bg=bg, fg=fg)

    def _apply_state(self, state):
        self._state = "disabled" if str(state) == "disabled" else "normal"
        if self._state == "disabled":
            self._paint(self._dbg, self._dfg)
            tk.Label.configure(self, cursor="arrow")
        else:
            self._paint(self._bg, self._fg)
            tk.Label.configure(self, cursor=self._cursor)

    def _hover_colors(self):
        return (self._abg or _darken(self._bg, self), self._afg or self._fg)

    def _on_enter(self, _e):
        if self._state == "normal":
            self._paint(*self._hover_colors())

    def _on_leave(self, _e):
        self._pressed = False
        if self._state == "normal":
            self._paint(self._bg, self._fg)

    def _on_press(self, _e):
        if self._state == "normal":
            self._pressed = True
            self._paint(*self._hover_colors())

    def _on_release(self, e):
        inside = 0 <= e.x < self.winfo_width() and 0 <= e.y < self.winfo_height()
        was_pressed, self._pressed = self._pressed, False
        if self._state == "normal" and was_pressed and inside:
            self.invoke()

    # ---- button API
    def invoke(self):
        if self._state == "normal" and self._command:
            return self._command()

    def configure(self, cnf=None, **kw):
        if cnf:
            kw.update(cnf)
        if not kw:
            return tk.Label.configure(self)
        if "command" in kw:
            self._command = kw.pop("command")
        if "bg" in kw or "background" in kw:
            self._bg = kw.pop("bg", kw.pop("background", None))
        if "fg" in kw or "foreground" in kw:
            self._fg = kw.pop("fg", kw.pop("foreground", None))
        if "activebackground" in kw:
            self._abg = kw.pop("activebackground")
        if "activeforeground" in kw:
            self._afg = kw.pop("activeforeground")
        if "disabledbackground" in kw:
            self._dbg = kw.pop("disabledbackground")
        if "disabledforeground" in kw:
            self._dfg = kw.pop("disabledforeground")
        state = kw.pop("state", self._state)
        if kw.get("relief") == "flat":
            kw.pop("relief")
        if kw:
            tk.Label.configure(self, **kw)
        self._apply_state(state)

    config = configure

    def cget(self, key):
        if key == "command":
            return self._command
        if key == "state":
            return self._state
        if key in ("bg", "background"):
            return self._bg
        if key in ("fg", "foreground"):
            return self._fg
        return tk.Label.cget(self, key)

    __getitem__ = cget
