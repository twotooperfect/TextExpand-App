"""
date_picker.py — Lightweight calendar popup for picking a date.

Usage
-----
    var = tk.StringVar(value="April 20, 2026")
    DatePickerPopup(parent_widget, var, fmt="%B %d, %Y")
    # After the popup closes, var.get() has the selected date string.
"""

import calendar
import tkinter as tk
from datetime import date

# Design tokens (duplicated to avoid circular imports from gui).
_BG      = "#0D0D14"
_PANEL   = "#13131C"
_SURFACE = "#1A1A26"
_BORDER  = "#2A2A3C"
_ACCENT  = "#7C5CFC"
_TEXT    = "#EEEEF8"
_MUTED   = "#7070A0"
_TODAY   = "#2DD4BF"
_HOV     = "#21212F"


class DatePickerPopup:
    """
    Opens a transient calendar window anchored near *parent*.
    Sets *var* to the chosen date (formatted with *fmt*) and closes.
    """

    def __init__(self, parent: tk.Widget, var: tk.StringVar,
                 fmt: str = "%B %d, %Y") -> None:
        self._var = var
        self._fmt = fmt

        # Parse existing value or fall back to today.
        try:
            from datetime import datetime
            self._selected = datetime.strptime(var.get(), fmt).date()
        except Exception:
            self._selected = date.today()

        self._viewing = date(self._selected.year, self._selected.month, 1)

        win = self._win = tk.Toplevel(parent)
        win.title("")
        win.configure(bg=_BG)
        win.resizable(False, False)
        win.grab_set()
        win.attributes("-topmost", True)
        win.overrideredirect(True)   # borderless popup

        self._build()

        win.update_idletasks()
        w = win.winfo_reqwidth()
        h = win.winfo_reqheight()

        # Try to position below the parent widget.
        try:
            rx = parent.winfo_rootx()
            ry = parent.winfo_rooty() + parent.winfo_height() + 4
        except Exception:
            rx = (win.winfo_screenwidth()  - w) // 2
            ry = (win.winfo_screenheight() - h) // 3

        # Keep on-screen
        sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
        rx = max(0, min(rx, sw - w))
        ry = max(0, min(ry, sh - h))
        win.geometry(f"{w}x{h}+{rx}+{ry}")

        # Dismiss on click-outside or Escape.
        win.bind("<Escape>", lambda _: win.destroy())
        win.bind("<FocusOut>", self._on_focus_out)

    # ── Build ─────────────────────────────────────────────────────────

    def _build(self) -> None:
        outer = tk.Frame(self._win, bg=_BORDER, padx=1, pady=1)
        outer.pack(fill="both", expand=True)

        inner = tk.Frame(outer, bg=_BG)
        inner.pack(fill="both", expand=True)

        # Nav bar
        nav = tk.Frame(inner, bg=_PANEL, padx=12, pady=8)
        nav.pack(fill="x")

        prev_btn = tk.Label(nav, text="◀", bg=_PANEL, fg=_MUTED,
                            font=("Helvetica", 12), cursor="hand2", padx=6)
        prev_btn.pack(side="left")
        prev_btn.bind("<Button-1>", lambda _: self._shift(-1))
        prev_btn.bind("<Enter>", lambda _e: prev_btn.config(fg=_TEXT))
        prev_btn.bind("<Leave>", lambda _e: prev_btn.config(fg=_MUTED))

        self._nav_lbl = tk.Label(nav, text="", bg=_PANEL, fg=_TEXT,
                                 font=("Helvetica", 12, "bold"), width=16)
        self._nav_lbl.pack(side="left", expand=True)

        next_btn = tk.Label(nav, text="▶", bg=_PANEL, fg=_MUTED,
                            font=("Helvetica", 12), cursor="hand2", padx=6)
        next_btn.pack(side="right")
        next_btn.bind("<Button-1>", lambda _: self._shift(1))
        next_btn.bind("<Enter>", lambda _e: next_btn.config(fg=_TEXT))
        next_btn.bind("<Leave>", lambda _e: next_btn.config(fg=_MUTED))

        # Calendar grid container
        self._grid = tk.Frame(inner, bg=_BG, padx=12, pady=8)
        self._grid.pack()

        # Today link
        today_row = tk.Frame(inner, bg=_BG, pady=6)
        today_row.pack(fill="x")
        today_lbl = tk.Label(today_row, text="Today", bg=_BG, fg=_ACCENT,
                             font=("Helvetica", 10), cursor="hand2")
        today_lbl.pack()
        today_lbl.bind("<Button-1>", lambda _: self._select(date.today()))

        self._render()

    def _render(self) -> None:
        for w in self._grid.winfo_children():
            w.destroy()

        y, m = self._viewing.year, self._viewing.month
        self._nav_lbl.config(text=date(y, m, 1).strftime("%B %Y"))

        # Day-of-week headers
        for col, abbr in enumerate(["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]):
            tk.Label(self._grid, text=abbr, bg=_BG, fg=_MUTED,
                     font=("Helvetica", 9, "bold"),
                     width=4, pady=2).grid(row=0, column=col)

        today = date.today()
        for row, week in enumerate(calendar.monthcalendar(y, m), start=1):
            for col, day in enumerate(week):
                if day == 0:
                    tk.Label(self._grid, text="", bg=_BG,
                             width=4).grid(row=row, column=col)
                    continue

                d = date(y, m, day)
                is_sel   = (d == self._selected)
                is_today = (d == today)

                norm_bg = _ACCENT if is_sel else _BG
                norm_fg = "white" if is_sel else (_TODAY if is_today else _TEXT)
                font    = ("Helvetica", 11, "bold") if (is_sel or is_today) \
                          else ("Helvetica", 11)

                lbl = tk.Label(self._grid, text=str(day),
                               bg=norm_bg, fg=norm_fg, font=font,
                               width=4, pady=5, cursor="hand2")
                lbl.grid(row=row, column=col)

                lbl.bind("<Button-1>", lambda _, dd=d: self._select(dd))
                lbl.bind("<Enter>",   lambda _, l=lbl, s=is_sel:
                         l.config(bg=_ACCENT if s else _HOV))
                lbl.bind("<Leave>",   lambda _, l=lbl, nb=norm_bg:
                         l.config(bg=nb))

    # ── Actions ───────────────────────────────────────────────────────

    def _shift(self, months: int) -> None:
        y, m = self._viewing.year, self._viewing.month
        m += months
        while m > 12: y += 1; m -= 12
        while m < 1:  y -= 1; m += 12
        self._viewing = date(y, m, 1)
        self._render()

    def _select(self, d: date) -> None:
        self._selected = d
        self._var.set(d.strftime(self._fmt))
        self._win.destroy()

    def _on_focus_out(self, event) -> None:
        # Only close if focus went outside this window entirely.
        try:
            if self._win.focus_get() is None:
                self._win.destroy()
        except Exception:
            pass
