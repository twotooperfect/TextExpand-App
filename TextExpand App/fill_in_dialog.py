"""
fill_in_dialog.py — Polished fill-in form dialog.

Opened whenever a snippet with {{field}} syntax is triggered.
Shows all fields in snippet order, collects values, returns result dict.
"""

from __future__ import annotations

import platform
import re
import tkinter as tk
from tkinter import ttk
from typing import Any, Dict, List, Optional

from fill_in_parser import parse_fields, substitute, token_tag, _tokenize, BUILTINS

_IS_MAC = platform.system() == "Darwin"

# ── Design tokens ─────────────────────────────────────────────────────────────
BG       = "#0D0D14"
PANEL    = "#13131C"
SURFACE  = "#1A1A26"
SURFACE2 = "#21212F"
BORDER   = "#2A2A3C"
ACCENT   = "#7C5CFC"
ACC_HOV  = "#9B7FFF"
TEXT     = "#EEEEF8"
MUTED    = "#7070A0"
GREEN    = "#2DD4BF"


def _fnt(*args):
    face = "Helvetica Neue" if _IS_MAC else "Segoe UI"
    return (face,) + (args if args else (13,))


# ── Built-in resolver for preview (runs on main thread, no dialog needed) ─────

def _resolve_builtins(text: str) -> str:
    from variables import BUILTIN_VARS
    _PAT = re.compile(r"\{\{([^}]+)\}\}")
    def _rep(m: re.Match) -> str:
        key = m.group(1).strip().lower().replace(" ", "_")
        return BUILTIN_VARS[key]() if key in BUILTIN_VARS else m.group(0)
    return _PAT.sub(_rep, text)


# ── Scrollable frame helper ───────────────────────────────────────────────────

class _ScrollFrame(tk.Frame):
    """A Frame that scrolls vertically inside a Canvas."""

    def __init__(self, parent, bg=BG, **kw):
        super().__init__(parent, bg=bg, **kw)

        self._canvas = tk.Canvas(self, bg=bg, highlightthickness=0,
                                 borderwidth=0)
        vsb = ttk.Scrollbar(self, orient="vertical",
                             command=self._canvas.yview)
        self._canvas.configure(yscrollcommand=vsb.set)

        vsb.pack(side="right", fill="y")
        self._canvas.pack(side="left", fill="both", expand=True)

        self.inner = tk.Frame(self._canvas, bg=bg)
        self._win_id = self._canvas.create_window(
            (0, 0), window=self.inner, anchor="nw")

        self.inner.bind("<Configure>", self._on_inner_configure)
        self._canvas.bind("<Configure>", self._on_canvas_configure)

        # Mousewheel
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self._canvas.bind_all(seq, self._on_wheel)

    def _on_inner_configure(self, _e):
        self._canvas.configure(scrollregion=self._canvas.bbox("all"))

    def _on_canvas_configure(self, e):
        self._canvas.itemconfig(self._win_id, width=e.width)

    def _on_wheel(self, e):
        if e.num == 4:
            self._canvas.yview_scroll(-1, "units")
        elif e.num == 5:
            self._canvas.yview_scroll(1, "units")
        else:
            delta = -1 if e.delta > 0 else 1
            self._canvas.yview_scroll(delta, "units")


# ── Individual field widgets ──────────────────────────────────────────────────

class _FieldGroup(tk.Frame):
    """Container for one fill-in field: label + input widget."""

    def __init__(self, parent, field: Dict[str, Any],
                 indent: bool = False, **kw):
        bg = kw.pop("bg", BG)
        super().__init__(parent, bg=bg, **kw)
        self._field  = field
        self._indent = indent

        pad_left = 28 if indent else 0
        body = tk.Frame(self, bg=bg, padx=pad_left)
        body.pack(fill="x", expand=True)

        name = field["name"]
        ftype = field["type"]

        if ftype != "optional":
            tk.Label(body, text=name.upper(), bg=bg, fg=MUTED,
                     font=_fnt(9, "bold"), anchor="w").pack(
                fill="x", pady=(0, 4))

        if ftype == "single":
            self._var = tk.StringVar(value=field.get("default", ""))
            self._widget = self._make_entry(body, self._var)

        elif ftype == "multiline":
            self._var = None
            self._widget = self._make_text(body,
                                           field.get("default", ""))

        elif ftype == "menu":
            self._var = tk.StringVar(value=field.get("default", ""))
            self._widget = self._make_combo(body, self._var,
                                            field.get("options", []))

        elif ftype == "optional":
            self._var = tk.BooleanVar(value=field.get("default", False))
            self._widget = self._make_check(body, self._var, name)

        elif ftype == "datepick":
            from datetime import date
            default = date.today().strftime(field.get("fmt", "%B %d, %Y"))
            self._var = tk.StringVar(value=default)
            self._widget = self._make_datepick(body, self._var,
                                               field.get("fmt", "%B %d, %Y"))

    # ── Widget factories ──────────────────────────────────────────────

    def _make_entry(self, parent, var: tk.StringVar) -> tk.Widget:
        wrap = tk.Frame(parent, bg=BORDER, padx=1, pady=1)
        wrap.pack(fill="x", pady=(0, 14))
        ent = tk.Entry(wrap, textvariable=var,
                       bg=SURFACE2, fg=TEXT, insertbackground=TEXT,
                       relief="flat", font=_fnt(13))
        ent.pack(fill="x", ipady=7, ipadx=10)
        ent.bind("<FocusIn>",  lambda _: wrap.config(bg=ACCENT))
        ent.bind("<FocusOut>", lambda _: wrap.config(bg=BORDER))
        return ent

    def _make_text(self, parent, default: str) -> tk.Widget:
        wrap = tk.Frame(parent, bg=BORDER, padx=1, pady=1)
        wrap.pack(fill="x", pady=(0, 14))
        txt = tk.Text(wrap, height=4, bg=SURFACE2, fg=TEXT,
                      insertbackground=TEXT, relief="flat",
                      font=_fnt(13), padx=10, pady=8, wrap="word")
        txt.insert("1.0", default)
        txt.pack(fill="x")
        txt.bind("<FocusIn>",  lambda _: wrap.config(bg=ACCENT))
        txt.bind("<FocusOut>", lambda _: wrap.config(bg=BORDER))
        return txt

    def _make_combo(self, parent, var: tk.StringVar,
                    options: List[str]) -> tk.Widget:
        style = ttk.Style()
        try:
            style.configure("Dark.TCombobox",
                fieldbackground=SURFACE2, background=SURFACE2,
                foreground=TEXT, selectbackground=ACCENT,
                selectforeground="white", arrowcolor=TEXT,
                bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER)
            style.map("Dark.TCombobox",
                fieldbackground=[("readonly", SURFACE2)],
                foreground=[("readonly", TEXT)])
        except Exception:
            pass

        combo = ttk.Combobox(parent, textvariable=var,
                             values=options, state="readonly",
                             font=_fnt(13), style="Dark.TCombobox")
        combo.pack(fill="x", pady=(0, 14), ipady=4)
        return combo

    def _make_check(self, parent, var: tk.BooleanVar,
                    label: str) -> tk.Widget:
        row = tk.Frame(parent, bg=BG)
        row.pack(fill="x", pady=(0, 8))

        self._check_lbl_var = tk.StringVar()
        self._update_check_style(var.get())

        chk = tk.Checkbutton(
            row, variable=var,
            bg=BG, fg=TEXT, selectcolor=ACCENT,
            activebackground=BG, activeforeground=TEXT,
            relief="flat", bd=0, padx=0,
            command=lambda: self._update_check_style(var.get()),
        )
        chk.pack(side="left", padx=(0, 8))

        lbl = tk.Label(row, text=label, bg=BG, fg=TEXT, font=_fnt(13))
        lbl.pack(side="left")
        lbl.bind("<Button-1>", lambda _: (var.set(not var.get()),
                                          self._update_check_style(var.get())))

        return chk

    def _make_datepick(self, parent, var: tk.StringVar,
                       fmt: str) -> tk.Widget:
        row = tk.Frame(parent, bg=BG)
        row.pack(fill="x", pady=(0, 14))
        row.columnconfigure(0, weight=1)

        wrap = tk.Frame(row, bg=BORDER, padx=1, pady=1)
        wrap.grid(row=0, column=0, sticky="ew", padx=(0, 8))

        ent = tk.Entry(wrap, textvariable=var,
                       bg=SURFACE2, fg=TEXT, insertbackground=TEXT,
                       relief="flat", font=_fnt(13))
        ent.pack(fill="x", ipady=7, ipadx=10)
        ent.bind("<FocusIn>",  lambda _: wrap.config(bg=ACCENT))
        ent.bind("<FocusOut>", lambda _: wrap.config(bg=BORDER))

        cal_btn = tk.Label(row, text="📅", bg=SURFACE, fg=TEXT,
                           font=_fnt(16), padx=8, pady=5,
                           cursor="hand2", relief="flat")
        cal_btn.grid(row=0, column=1)
        cal_btn.bind("<Button-1>",
                     lambda _: self._open_calendar(cal_btn, var, fmt))
        cal_btn.bind("<Enter>", lambda _: cal_btn.config(bg=SURFACE2))
        cal_btn.bind("<Leave>", lambda _: cal_btn.config(bg=SURFACE))

        return ent

    def _open_calendar(self, anchor, var, fmt):
        from date_picker import DatePickerPopup
        DatePickerPopup(anchor, var, fmt)

    def _update_check_style(self, checked: bool) -> None:
        pass  # Placeholder; appearance handled by tk.Checkbutton

    # ── Value accessor ────────────────────────────────────────────────

    def get_value(self) -> Any:
        ftype = self._field["type"]
        if ftype in ("single", "menu", "datepick", "optional"):
            return self._var.get()
        elif ftype == "multiline":
            return self._widget.get("1.0", "end-1c")

    # ── Enable / disable (for nested optional fields) ─────────────────

    def set_enabled(self, enabled: bool) -> None:
        state = "normal" if enabled else "disabled"
        try:
            self._widget.configure(state=state)
        except tk.TclError:
            pass


# ── Main dialog ───────────────────────────────────────────────────────────────

class FillInDialog:
    """
    Comprehensive fill-in form dialog.

    Parameters
    ----------
    parent         : tk.Tk root window
    content        : raw snippet expansion text
    snippet_name   : displayed in the header
    snippet_abbr   : displayed in the header
    """

    def __init__(self, parent: tk.Tk, content: str,
                 snippet_name: str = "", snippet_abbr: str = "") -> None:
        self.result: Optional[Dict[str, str]] = None

        self._content = content
        self._fields  = parse_fields(content)

        # Map opt-name → [child field names]
        self._opt_children: Dict[str, List[str]] = {}
        for f in self._fields:
            if f.get("parent_opt"):
                self._opt_children.setdefault(
                    f["parent_opt"], []).append(f["name"])

        # Map field name → FieldGroup widget
        self._groups: Dict[str, _FieldGroup] = {}

        self._build(parent, snippet_name, snippet_abbr)

    # ── Build ─────────────────────────────────────────────────────────

    def _build(self, parent, snippet_name, snippet_abbr) -> None:
        d = self._dlg = tk.Toplevel(parent)
        d.title(snippet_name or "Fill In")
        d.configure(bg=BG)
        d.grab_set()
        d.attributes("-topmost", True)
        d.lift()

        # ── Header ──────────────────────────────────────────────────
        hdr = tk.Frame(d, bg=PANEL, padx=22, pady=14)
        hdr.pack(fill="x")

        badge = tk.Frame(hdr, bg=ACCENT, padx=10, pady=6)
        badge.pack(side="left", padx=(0, 12))
        tk.Label(badge, text="✦", bg=ACCENT, fg="white",
                 font=_fnt(14)).pack()

        info = tk.Frame(hdr, bg=PANEL)
        info.pack(side="left")
        tk.Label(info, text=snippet_name or "Fill In Fields",
                 bg=PANEL, fg=TEXT, font=_fnt(14, "bold")).pack(anchor="w")
        if snippet_abbr:
            tk.Label(info, text=f"Triggered by  {snippet_abbr}",
                     bg=PANEL, fg=MUTED, font=_fnt(10)).pack(anchor="w")

        _sep_h(d)

        # ── Scroll body ──────────────────────────────────────────────
        sf = _ScrollFrame(d, bg=BG)
        sf.pack(fill="both", expand=True, padx=0, pady=0)

        body = tk.Frame(sf.inner, bg=BG, padx=28, pady=20)
        body.pack(fill="x", expand=True)

        tab_order: List[tk.Widget] = []

        for field in self._fields:
            name   = field["name"]
            indent = bool(field.get("parent_opt"))

            grp = _FieldGroup(body, field, indent=indent, bg=BG)
            grp.pack(fill="x")
            self._groups[name] = grp

            # Initially disable nested fields whose parent opt is unchecked.
            if indent:
                parent_opt = field["parent_opt"]
                parent_grp = self._groups.get(parent_opt)
                if parent_grp:
                    checked = parent_grp.get_value()
                    if not checked:
                        grp.set_enabled(False)

            # Wire opt toggle to enable/disable children.
            if field["type"] == "optional":
                chk = grp._widget
                var = grp._var
                var.trace_add("write", lambda *_, n=name: self._on_opt_toggle(n))

            tab_order.append(grp._widget)

        # Tab / Enter navigation between single-line entries.
        entries = [w for w in tab_order
                   if isinstance(w, tk.Entry)]
        for i, ent in enumerate(entries):
            next_ent = entries[i + 1] if i + 1 < len(entries) else None
            ent.bind("<Return>",
                     lambda _, nxt=next_ent: nxt.focus_set() if nxt else self._submit())
            ent.bind("<Tab>",
                     lambda _, nxt=next_ent: (nxt.focus_set() if nxt else None,
                                              "break")[1])

        if entries:
            entries[0].focus_set()

        # ── Button bar ───────────────────────────────────────────────
        _sep_h(d)
        btns = tk.Frame(d, bg=PANEL, padx=22, pady=12)
        btns.pack(fill="x")

        _flat_btn(btns, "Preview", self._preview,
                  bg=SURFACE, hover_bg=SURFACE2).pack(side="left")

        _flat_btn(btns, "Cancel", self._cancel,
                  bg=SURFACE, hover_bg=SURFACE2).pack(side="right", padx=(8, 0))
        _accent_btn(btns, "Insert  ▶", self._submit).pack(side="right")

        d.bind("<Escape>", lambda _: self._cancel())

        # Size and center.
        max_h  = min(700, d.winfo_screenheight() - 120)
        width  = 560
        sf.configure(height=max_h - 180)
        sw, sh = d.winfo_screenwidth(), d.winfo_screenheight()
        d.geometry(f"{width}x{max_h}+{(sw - width) // 2}+{(sh - max_h) // 3}")
        d.resizable(True, True)
        d.minsize(480, 320)

        d.wait_window()

    # ── Opt toggle ────────────────────────────────────────────────────

    def _on_opt_toggle(self, opt_name: str) -> None:
        grp = self._groups.get(opt_name)
        if not grp:
            return
        checked = bool(grp.get_value())
        for child_name in self._opt_children.get(opt_name, []):
            child_grp = self._groups.get(child_name)
            if child_grp:
                child_grp.set_enabled(checked)

    # ── Value collection ──────────────────────────────────────────────

    def _collect(self) -> Dict[str, str]:
        """
        Gather all widget values.  Opt sections are rendered to their
        body string (with nested substitution) or '' if unchecked.
        """
        raw: Dict[str, Any] = {}
        for name, grp in self._groups.items():
            raw[name] = grp.get_value()

        values: Dict[str, str] = {}
        for field in self._fields:
            name  = field["name"]
            ftype = field["type"]
            val   = raw.get(name)

            if ftype == "optional":
                if val:  # checked — render body with nested substitutions
                    body = field.get("body", "")
                    body = substitute(body, raw)
                    body = _resolve_builtins(body)
                    values[name] = body
                else:
                    values[name] = ""
            elif ftype in ("single", "multiline", "datepick"):
                values[name] = str(val or "")
            elif ftype == "menu":
                values[name] = str(val or "")

        return values

    # ── Actions ───────────────────────────────────────────────────────

    def _submit(self) -> None:
        self.result = self._collect()
        self._dlg.destroy()

    def _cancel(self) -> None:
        self.result = None
        self._dlg.destroy()

    def _preview(self) -> None:
        vals   = self._collect()
        text   = substitute(self._content, vals)
        text   = _resolve_builtins(text)
        _PreviewWindow(self._dlg, text)


# ── Preview window ────────────────────────────────────────────────────────────

class _PreviewWindow:
    def __init__(self, parent, text: str) -> None:
        d = tk.Toplevel(parent)
        d.title("Preview")
        d.configure(bg=BG)
        d.grab_set()
        d.attributes("-topmost", True)

        hdr = tk.Frame(d, bg=PANEL, padx=20, pady=10)
        hdr.pack(fill="x")
        tk.Label(hdr, text="Expansion Preview",
                 bg=PANEL, fg=TEXT, font=_fnt(13, "bold")).pack(side="left")

        _sep_h(d)

        frm = tk.Frame(d, bg=BG, padx=20, pady=16)
        frm.pack(fill="both", expand=True)

        txt = tk.Text(frm, bg=SURFACE, fg=TEXT, relief="flat",
                      font=_fnt(12), wrap="word", padx=14, pady=12,
                      state="normal", height=18)
        txt.pack(fill="both", expand=True)
        txt.insert("1.0", text)
        txt.configure(state="disabled")

        _sep_h(d)
        btns = tk.Frame(d, bg=PANEL, padx=20, pady=10)
        btns.pack(fill="x")
        _flat_btn(btns, "Close", d.destroy,
                  bg=SURFACE, hover_bg=SURFACE2).pack(side="right")

        w, h = 560, 480
        sw, sh = d.winfo_screenwidth(), d.winfo_screenheight()
        d.geometry(f"{w}x{h}+{(sw - w) // 2}+{(sh - h) // 3}")
        d.bind("<Escape>", lambda _: d.destroy())


# ── UI helpers ────────────────────────────────────────────────────────────────

def _sep_h(parent):
    tk.Frame(parent, bg=BORDER, height=1).pack(fill="x")


def _flat_btn(parent, text, cmd, bg=SURFACE, hover_bg=SURFACE2,
              fg=TEXT, hover_fg=TEXT):
    lbl = tk.Label(parent, text=text, bg=bg, fg=fg,
                   font=_fnt(12), padx=14, pady=7, cursor="hand2")
    lbl.bind("<Enter>",    lambda _: lbl.config(bg=hover_bg, fg=hover_fg))
    lbl.bind("<Leave>",    lambda _: lbl.config(bg=bg, fg=fg))
    lbl.bind("<Button-1>", lambda _: cmd())
    return lbl


def _accent_btn(parent, text, cmd):
    return _flat_btn(parent, text, cmd,
                     bg=ACCENT, hover_bg=ACC_HOV,
                     fg="white", hover_fg="white")
