"""
gui.py — Tkinter UI with a modern dark theme.

Threading model
---------------
Main thread     : tkinter mainloop (owns all widget operations)
Tray thread     : pystray icon on Windows (run_detached daemon thread)
Listener thread : pynput (managed by expander.py)
Worker threads  : one-shot threads per expansion event

Non-main threads marshal back via root.after(0, fn).
"""

import platform
import threading
import tkinter as tk
from tkinter import messagebox, ttk
from typing import Dict, List, Optional

# Syntax-highlight tag definitions for the expansion editor.
_HL_TAGS = {
    "hl_single":  {"background": "#1C3659", "foreground": "#7EB8FF"},
    "hl_ml":      {"background": "#173355", "foreground": "#7EB8FF"},
    "hl_menu":    {"background": "#1A3D26", "foreground": "#6EDE9E"},
    "hl_opt":     {"background": "#3D2E0A", "foreground": "#FFBC40"},
    "hl_datepick":{"background": "#29194A", "foreground": "#C4A0FF"},
    "hl_builtin": {"background": "#2A2A3C", "foreground": "#9090B8"},
}

_IS_MAC = platform.system() == "Darwin"

# ── Optional third-party ──────────────────────────────────────────────────────
try:
    import pystray
    from pystray import MenuItem as _Item
    _HAS_PYSTRAY = True
except ImportError:
    _HAS_PYSTRAY = False

try:
    from PIL import Image, ImageDraw
    _HAS_PIL = True
except ImportError:
    _HAS_PIL = False


# ── Design tokens ─────────────────────────────────────────────────────────────
BG       = "#0D0D14"   # window background
PANEL    = "#13131C"   # sidebar / header panel
SURFACE  = "#1A1A26"   # card / list background
SURFACE2 = "#21212F"   # hover / alternate row
BORDER   = "#2A2A3C"   # subtle dividers
ACCENT   = "#7C5CFC"   # primary purple
ACC_HOV  = "#9B7FFF"   # accent hover
TEXT     = "#EEEEF8"   # primary text
MUTED    = "#7070A0"   # secondary / hint text
GREEN    = "#2DD4BF"   # active indicator
AMBER    = "#F59E0B"   # paused indicator
RED      = "#F87171"   # delete / danger


def _fnt(*args):
    """Return a font tuple using the best available face."""
    face = "Helvetica Neue" if _IS_MAC else "Segoe UI"
    if not args:
        return (face, 13)
    return (face,) + args


# ── Tray icon image ───────────────────────────────────────────────────────────

def _make_icon_image(enabled: bool = True) -> Optional["Image.Image"]:
    if not _HAS_PIL:
        return None
    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    fill = (124, 92, 252, 255) if enabled else (100, 100, 130, 255)
    draw.ellipse([4, 4, size - 4, size - 4], fill=fill)
    try:
        from PIL import ImageFont
        font = ImageFont.load_default()
        bbox = draw.textbbox((0, 0), "TE", font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    except Exception:
        tw, th = 10, 8
        font = None
    draw.text(((size - tw) // 2, (size - th) // 2), "TE",
              fill=(255, 255, 255, 255), font=font)
    return img


# ── Reusable widget helpers ───────────────────────────────────────────────────

class _FlatBtn(tk.Label):
    """
    A flat, hover-aware button built from a Label.
    Avoids the platform-specific relief quirks of tk.Button.
    """
    def __init__(self, parent, text, command,
                 bg=SURFACE2, fg=TEXT,
                 hover_bg=BORDER, hover_fg=TEXT,
                 padx=14, pady=7, **kw):
        super().__init__(parent, text=text,
                         bg=bg, fg=fg,
                         font=_fnt(12),
                         padx=padx, pady=pady,
                         cursor="hand2", **kw)
        self._bg = bg; self._fg = fg
        self._hbg = hover_bg; self._hfg = hover_fg
        self._cmd = command
        self.bind("<Enter>",   self._on_enter)
        self.bind("<Leave>",   self._on_leave)
        self.bind("<Button-1>", self._on_click)

    def _on_enter(self, _e): self.config(bg=self._hbg, fg=self._hfg)
    def _on_leave(self, _e): self.config(bg=self._bg,  fg=self._fg)
    def _on_click(self, _e): self._cmd()

    def update_text(self, text): self.config(text=text)


class _AccentBtn(_FlatBtn):
    """Primary call-to-action button in accent colour."""
    def __init__(self, parent, text, command, **kw):
        super().__init__(parent, text=text, command=command,
                         bg=ACCENT, fg="white",
                         hover_bg=ACC_HOV, hover_fg="white",
                         **kw)


class _BorderedEntry(tk.Frame):
    """
    Entry wrapped in a Frame that draws a 1 px accent border on focus.
    Returns self.entry as the underlying tk.Entry.
    """
    def __init__(self, parent, width=28, **kw):
        super().__init__(parent, bg=BORDER, padx=1, pady=1)
        self.entry = tk.Entry(
            self,
            width=width,
            bg=SURFACE2, fg=TEXT,
            insertbackground=TEXT,
            relief="flat",
            font=_fnt(12),
            **kw,
        )
        self.entry.pack(fill="x", ipady=6, ipadx=8)
        self.entry.bind("<FocusIn>",  self._hi)
        self.entry.bind("<FocusOut>", self._lo)

    def _hi(self, _e): self.config(bg=ACCENT)
    def _lo(self, _e): self.config(bg=BORDER)

    # Delegate common methods so callers can use this like an Entry.
    def get(self):               return self.entry.get()
    def insert(self, idx, val):  self.entry.insert(idx, val)
    def delete(self, *a):        self.entry.delete(*a)
    def focus_set(self):         self.entry.focus_set()


def _sep(parent, orient="horizontal"):
    """Thin separator line."""
    if orient == "horizontal":
        return tk.Frame(parent, bg=BORDER, height=1)
    return tk.Frame(parent, bg=BORDER, width=1)


# ── FillInDialog ──────────────────────────────────────────────────────────────

# FillInDialog is now in fill_in_dialog.py — imported by variables.py.


# ── MenuConfigDialog ─────────────────────────────────────────────────────────

class _MenuConfigDialog:
    """Sub-dialog: configure a {{menu:...}} field before inserting it."""

    def __init__(self, parent):
        self.result: Optional[str] = None
        d = self._dlg = tk.Toplevel(parent)
        d.title("Configure Menu Field")
        d.configure(bg=BG)
        d.grab_set()
        d.resizable(False, False)

        hdr = tk.Frame(d, bg=PANEL, padx=20, pady=12)
        hdr.pack(fill="x")
        tk.Label(hdr, text="Popup Menu  —  configure options",
                 bg=PANEL, fg=TEXT, font=_fnt(13, "bold")).pack(side="left")
        tk.Frame(d, bg=BORDER, height=1).pack(fill="x")

        body = tk.Frame(d, bg=BG, padx=22, pady=16)
        body.pack(fill="both", expand=True)

        tk.Label(body, text="FIELD NAME", bg=BG, fg=MUTED,
                 font=_fnt(9, "bold")).pack(anchor="w", pady=(0, 4))
        name_wrap = tk.Frame(body, bg=BORDER, padx=1, pady=1)
        name_wrap.pack(fill="x", pady=(0, 14))
        self._name = tk.Entry(name_wrap, bg=SURFACE2, fg=TEXT,
                              insertbackground=TEXT, relief="flat",
                              font=_fnt(13))
        self._name.pack(fill="x", ipady=6, ipadx=8)
        self._name.bind("<FocusIn>",  lambda _: name_wrap.config(bg=ACCENT))
        self._name.bind("<FocusOut>", lambda _: name_wrap.config(bg=BORDER))

        tk.Label(body, text="OPTIONS  (one per line)",
                 bg=BG, fg=MUTED, font=_fnt(9, "bold")).pack(
            anchor="w", pady=(0, 4))
        opts_wrap = tk.Frame(body, bg=BORDER, padx=1, pady=1)
        opts_wrap.pack(fill="x", pady=(0, 6))
        self._opts = tk.Text(opts_wrap, height=6, bg=SURFACE2, fg=TEXT,
                             insertbackground=TEXT, relief="flat",
                             font=_fnt(13), padx=8, pady=6)
        self._opts.pack(fill="x")
        self._opts.bind("<FocusIn>",  lambda _: opts_wrap.config(bg=ACCENT))
        self._opts.bind("<FocusOut>", lambda _: opts_wrap.config(bg=BORDER))
        self._opts.insert("1.0", "Option 1\nOption 2\nOption 3")

        tk.Frame(d, bg=BORDER, height=1).pack(fill="x")
        btns = tk.Frame(d, bg=PANEL, padx=20, pady=10)
        btns.pack(fill="x")
        _FlatBtn(btns, "Cancel", self._cancel,
                 bg=SURFACE, hover_bg=SURFACE2).pack(side="right", padx=(8, 0))
        _AccentBtn(btns, "Insert", self._insert).pack(side="right")

        d.bind("<Escape>", lambda _: self._cancel())
        w, h = 400, 380
        sw, sh = d.winfo_screenwidth(), d.winfo_screenheight()
        d.geometry(f"{w}x{h}+{(sw-w)//2}+{(sh-h)//3}")
        self._name.focus_set()
        d.wait_window()

    def _insert(self):
        name = self._name.get().strip()
        opts_raw = self._opts.get("1.0", "end-1c").strip()
        if not name or not opts_raw:
            return
        opts = [o.strip() for o in opts_raw.splitlines() if o.strip()]
        self.result = "{{menu:" + name + "|" + "|".join(opts) + "}}"
        self._dlg.destroy()

    def _cancel(self):
        self._dlg.destroy()


# ── SnippetDialog ─────────────────────────────────────────────────────────────

class SnippetDialog:
    """
    Modal for adding or editing a snippet.
    Includes fill-in toolbar, syntax highlighting, and Test Fill-Ins button.
    result : (abbreviation, expansion, description) or None.
    """

    def __init__(self, parent, abbreviation="", expansion="", description=""):
        self.result = None
        self._parent = parent
        editing = bool(abbreviation)

        d = self._dlg = tk.Toplevel(parent)
        d.title("Edit Snippet" if editing else "New Snippet")
        d.configure(bg=BG)
        d.grab_set()
        d.minsize(560, 500)

        # ── Header ──────────────────────────────────────────────────
        hdr = tk.Frame(d, bg=PANEL, padx=22, pady=14)
        hdr.pack(fill="x")
        icon = "✎" if editing else "＋"
        tk.Label(hdr, text=icon, bg=PANEL, fg=ACCENT,
                 font=_fnt(18)).pack(side="left", padx=(0, 10))
        tk.Label(hdr,
                 text="Edit Snippet" if editing else "New Snippet",
                 bg=PANEL, fg=TEXT, font=_fnt(14, "bold")).pack(side="left")

        _sep(d).pack(fill="x")

        # ── Body ────────────────────────────────────────────────────
        frm = tk.Frame(d, bg=BG, padx=24, pady=18)
        frm.pack(fill="both", expand=True)
        frm.columnconfigure(1, weight=1)
        frm.rowconfigure(4, weight=1)

        def _lbl(text, row):
            tk.Label(frm, text=text, bg=BG, fg=MUTED,
                     font=_fnt(10, "bold"), anchor="w").grid(
                row=row, column=0, columnspan=2, sticky="w", pady=(0, 4))

        # Abbreviation
        _lbl("ABBREVIATION", 0)
        self._abbr = _BorderedEntry(frm, width=22)
        self._abbr.grid(row=1, column=0, sticky="w", pady=(0, 4))
        self._abbr.insert(0, abbreviation)

        tk.Label(frm, text="Tip: prefix with  ;  to prevent accidental matches",
                 bg=BG, fg=MUTED, font=_fnt(9)).grid(
            row=2, column=0, columnspan=2, sticky="w", pady=(0, 14))

        # Expansion label + fill-in toolbar on the same row
        exp_hdr = tk.Frame(frm, bg=BG)
        exp_hdr.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(0, 6))
        tk.Label(exp_hdr, text="EXPANSION", bg=BG, fg=MUTED,
                 font=_fnt(10, "bold")).pack(side="left")
        self._build_fill_in_toolbar(exp_hdr)

        # Expansion text area
        txt_wrap = tk.Frame(frm, bg=BORDER, padx=1, pady=1)
        txt_wrap.grid(row=4, column=0, columnspan=2, sticky="nsew", pady=(0, 4))
        txt_wrap.columnconfigure(0, weight=1)
        txt_wrap.rowconfigure(0, weight=1)

        self._expansion = tk.Text(
            txt_wrap, height=9, wrap="word",
            bg=SURFACE2, fg=TEXT, insertbackground=TEXT,
            relief="flat", font=_fnt(12),
            padx=10, pady=8,
            tabs=("1c",),
        )
        sb = ttk.Scrollbar(txt_wrap, command=self._expansion.yview)
        self._expansion.configure(yscrollcommand=sb.set)
        self._expansion.grid(row=0, column=0, sticky="nsew")
        sb.grid(row=0, column=1, sticky="ns")

        # Configure syntax-highlight tags
        for tag, cfg in _HL_TAGS.items():
            self._expansion.tag_configure(tag, **cfg)

        self._expansion.insert("1.0", expansion)
        self._apply_highlighting()

        self._expansion.bind("<FocusIn>",  lambda _: txt_wrap.config(bg=ACCENT))
        self._expansion.bind("<FocusOut>", lambda _: txt_wrap.config(bg=BORDER))
        self._expansion.bind("<KeyRelease>", lambda _: self._apply_highlighting())

        # Legend row
        legend = tk.Frame(frm, bg=BG)
        legend.grid(row=5, column=0, columnspan=2, sticky="w", pady=(4, 10))
        self._build_legend(legend)

        # Description
        _lbl("DESCRIPTION  (optional)", 6)
        self._desc = _BorderedEntry(frm, width=44)
        self._desc.grid(row=7, column=0, columnspan=2, sticky="ew", pady=(0, 4))
        self._desc.insert(0, description)

        _sep(d).pack(fill="x")

        # ── Buttons ─────────────────────────────────────────────────
        btns = tk.Frame(d, bg=PANEL, padx=22, pady=12)
        btns.pack(fill="x")

        _FlatBtn(btns, "⏵ Test Fill-Ins", self._test_fill_ins,
                 bg=SURFACE, hover_bg=SURFACE2).pack(side="left")

        _FlatBtn(btns, "Cancel", self._cancel,
                 bg=SURFACE, hover_bg=SURFACE2).pack(side="right", padx=(8, 0))
        _AccentBtn(btns, "Save Snippet", self._save).pack(side="right")

        d.bind("<Escape>", lambda _: self._cancel())

        w, h = 660, 600
        sw, sh = d.winfo_screenwidth(), d.winfo_screenheight()
        d.geometry(f"{w}x{h}+{(sw - w) // 2}+{(sh - h) // 3}")
        d.resizable(True, True)

        (self._abbr if not editing else self._expansion).focus_set()
        d.wait_window()

    # ── Fill-in toolbar ───────────────────────────────────────────────

    def _build_fill_in_toolbar(self, parent: tk.Frame) -> None:
        """Row of small insert-buttons packed to the right of the label."""
        toolbar = tk.Frame(parent, bg=BG)
        toolbar.pack(side="right")

        def _insert(text: str, select_from: int = 2, select_len: int = 0):
            """Insert *text* at cursor; optionally select a range for quick edit."""
            idx = self._expansion.index(tk.INSERT)
            self._expansion.insert(idx, text)
            if select_len:
                r, c = map(int, idx.split("."))
                sel_start = f"{r}.{c + select_from}"
                sel_end   = f"{r}.{c + select_from + select_len}"
                self._expansion.tag_add(tk.SEL, sel_start, sel_end)
                self._expansion.mark_set(tk.INSERT, sel_end)
            self._expansion.focus_set()
            self._apply_highlighting()

        def _btn(label, tip, cmd):
            b = _FlatBtn(toolbar, label, cmd,
                         bg=SURFACE, hover_bg=BORDER,
                         padx=8, pady=3)
            b.pack(side="left", padx=2)
            return b

        _btn("Aa",       "Single-line field",
             lambda: _insert("{{Field Name}}", 2, 10))
        _btn("¶",        "Multi-line field",
             lambda: _insert("{{ml:Field Name}}", 5, 10))
        _btn("▾",        "Popup menu",
             self._insert_menu)
        _btn("☐",        "Optional section",
             lambda: _insert("{{opt:Label|content}}", 6, 5))
        _btn("📅",       "Date picker",
             lambda: _insert("{{datepick:Field Name}}", 11, 10))
        tk.Frame(toolbar, bg=BORDER, width=1, height=20).pack(
            side="left", padx=6, pady=2)
        _btn("{{date}}", "Auto date (today)",
             lambda: _insert("{{date}}"))
        _btn("{{time}}", "Auto time",
             lambda: _insert("{{time}}"))

    def _insert_menu(self) -> None:
        dlg = _MenuConfigDialog(self._dlg)
        if dlg.result:
            idx = self._expansion.index(tk.INSERT)
            self._expansion.insert(idx, dlg.result)
            self._apply_highlighting()

    # ── Syntax highlighting ───────────────────────────────────────────

    def _apply_highlighting(self) -> None:
        content = self._expansion.get("1.0", "end-1c")
        for tag in _HL_TAGS:
            self._expansion.tag_remove(tag, "1.0", "end")
        try:
            from fill_in_parser import _tokenize, token_tag
            for token_str, start, end in _tokenize(content):
                tag = token_tag(token_str)
                si = f"1.0+{start}c"
                ei = f"1.0+{end}c"
                self._expansion.tag_add(tag, si, ei)
        except Exception:
            pass

    # ── Legend ────────────────────────────────────────────────────────

    def _build_legend(self, parent: tk.Frame) -> None:
        items = [
            ("hl_single",   "Single / Multi"),
            ("hl_menu",     "Menu"),
            ("hl_opt",      "Optional"),
            ("hl_datepick", "Date"),
            ("hl_builtin",  "Auto-macro"),
        ]
        for tag, label in items:
            cfg = _HL_TAGS[tag]
            dot = tk.Label(parent, text="●", bg=BG,
                           fg=cfg["foreground"], font=_fnt(10))
            dot.pack(side="left")
            tk.Label(parent, text=label, bg=BG, fg=MUTED,
                     font=_fnt(9)).pack(side="left", padx=(2, 10))

    # ── Test Fill-Ins ─────────────────────────────────────────────────

    def _test_fill_ins(self) -> None:
        content = self._expansion.get("1.0", "end-1c")
        from fill_in_parser import has_fill_ins
        if not has_fill_ins(content):
            messagebox.showinfo(
                "No Fill-In Fields",
                "This snippet has no fill-in fields.\n\n"
                "Use the toolbar above to insert  {{Field Name}},  {{menu:…}},  etc.",
                parent=self._dlg,
            )
            return
        abbr = self._abbr.get().strip() or "(unsaved)"
        desc = self._desc.get().strip() or "Preview"
        from fill_in_dialog import FillInDialog
        FillInDialog(self._dlg, content,
                     snippet_name=desc, snippet_abbr=abbr)

    # ── Save / Cancel ─────────────────────────────────────────────────

    def _save(self):
        abbr = self._abbr.get().strip()
        exp  = self._expansion.get("1.0", "end-1c")
        desc = self._desc.get().strip()
        if not abbr:
            messagebox.showwarning("Missing Abbreviation",
                                   "Please enter an abbreviation.",
                                   parent=self._dlg)
            return
        if not exp.strip():
            messagebox.showwarning("Missing Expansion",
                                   "Please enter the expansion text.",
                                   parent=self._dlg)
            return
        self.result = (abbr, exp, desc)
        self._dlg.destroy()

    def _cancel(self):
        self._dlg.destroy()


# ── SettingsWindow ────────────────────────────────────────────────────────────

class SettingsWindow:
    """Main snippet-management window."""

    def __init__(self, root: tk.Tk, snippet_manager, expander) -> None:
        self._root = root
        self._sm   = snippet_manager
        self._exp  = expander
        self._setup_window()
        self._apply_theme()
        self._build_ui()
        self._refresh_list()

    # ── Window setup ──────────────────────────────────────────────────

    def _setup_window(self) -> None:
        self._root.title("TextExpand")
        self._root.configure(bg=BG)
        self._root.minsize(680, 460)
        w, h = 820, 600
        sw = self._root.winfo_screenwidth()
        sh = self._root.winfo_screenheight()
        self._root.geometry(f"{w}x{h}+{(sw - w) // 2}+{(sh - h) // 3}")

    def _apply_theme(self) -> None:
        style = ttk.Style(self._root)
        try:
            style.theme_use("clam")
        except Exception:
            pass

        # Treeview body
        style.configure("Dark.Treeview",
            background=SURFACE,
            foreground=TEXT,
            rowheight=46,
            fieldbackground=SURFACE,
            borderwidth=0,
            font=_fnt(13),
        )
        style.configure("Dark.Treeview.Heading",
            background=PANEL,
            foreground=MUTED,
            relief="flat",
            borderwidth=0,
            font=_fnt(10, "bold"),
            padding=(14, 10),
        )
        style.map("Dark.Treeview",
            background=[("selected", ACCENT)],
            foreground=[("selected", "white")],
        )
        style.map("Dark.Treeview.Heading",
            background=[("active", SURFACE2)],
        )
        # Scrollbar
        style.configure("Dark.Vertical.TScrollbar",
            background=SURFACE2,
            troughcolor=SURFACE,
            borderwidth=0,
            arrowcolor=MUTED,
            relief="flat",
        )
        style.map("Dark.Vertical.TScrollbar",
            background=[("active", BORDER)],
        )

    # ── UI construction ───────────────────────────────────────────────

    def _build_ui(self) -> None:
        self._build_header()
        _sep(self._root).pack(fill="x")
        self._build_toolbar()
        _sep(self._root).pack(fill="x")
        self._build_list()
        _sep(self._root).pack(fill="x")
        self._build_statusbar()

    def _build_header(self) -> None:
        hdr = tk.Frame(self._root, bg=PANEL, padx=20, pady=14)
        hdr.pack(fill="x")

        # Left: logo mark + title
        left = tk.Frame(hdr, bg=PANEL)
        left.pack(side="left")

        badge = tk.Frame(left, bg=ACCENT, padx=10, pady=6)
        badge.pack(side="left", padx=(0, 12))
        tk.Label(badge, text="⌨", bg=ACCENT, fg="white",
                 font=_fnt(16)).pack()

        title_col = tk.Frame(left, bg=PANEL)
        title_col.pack(side="left")
        tk.Label(title_col, text="TextExpand", bg=PANEL, fg=TEXT,
                 font=_fnt(17, "bold")).pack(anchor="w")
        tk.Label(title_col, text="System-wide text snippets",
                 bg=PANEL, fg=MUTED, font=_fnt(10)).pack(anchor="w")

        # Right: status pill + toggle
        right = tk.Frame(hdr, bg=PANEL)
        right.pack(side="right")

        # Status pill (Canvas-drawn rounded rect look via padded label)
        self._pill_frame = tk.Frame(right, bg=GREEN, padx=10, pady=4)
        self._pill_frame.pack(side="left", padx=(0, 14))
        self._pill_lbl = tk.Label(self._pill_frame,
                                  text="● Active",
                                  bg=GREEN, fg="#003322",
                                  font=_fnt(11, "bold"))
        self._pill_lbl.pack()

        self._toggle_btn = _FlatBtn(
            right, "Pause", self._toggle_expander,
            bg=SURFACE2, hover_bg=BORDER,
        )
        self._toggle_btn.pack(side="left")

    def _build_toolbar(self) -> None:
        bar = tk.Frame(self._root, bg=PANEL, padx=16, pady=10)
        bar.pack(fill="x")

        # Action buttons
        _AccentBtn(bar, "＋  New Snippet", self._add,
                   pady=8).pack(side="left", padx=(0, 8))

        _FlatBtn(bar, "✎  Edit", self._edit,
                 bg=SURFACE, hover_bg=SURFACE2).pack(side="left", padx=(0, 6))

        _FlatBtn(bar, "✕  Delete", self._delete,
                 bg=SURFACE, fg=RED, hover_bg=SURFACE2,
                 hover_fg=RED).pack(side="left")

        # Search
        right = tk.Frame(bar, bg=PANEL)
        right.pack(side="right")

        tk.Label(right, text="🔍", bg=PANEL, fg=MUTED,
                 font=_fnt(13)).pack(side="left", padx=(0, 6))

        self._search_var = tk.StringVar()
        self._search_var.trace_add("write", lambda *_: self._refresh_list())

        search_wrap = tk.Frame(right, bg=BORDER, padx=1, pady=1)
        search_wrap.pack(side="left")
        self._search_entry = tk.Entry(
            search_wrap,
            textvariable=self._search_var,
            width=24,
            bg=SURFACE2, fg=TEXT,
            insertbackground=TEXT,
            relief="flat",
            font=_fnt(12),
        )
        self._search_entry.pack(ipady=6, ipadx=8)
        self._search_entry.bind(
            "<FocusIn>",  lambda _: search_wrap.config(bg=ACCENT))
        self._search_entry.bind(
            "<FocusOut>", lambda _: search_wrap.config(bg=BORDER))

    def _build_list(self) -> None:
        outer = tk.Frame(self._root, bg=BG)
        outer.pack(fill="both", expand=True)
        outer.columnconfigure(0, weight=1)
        outer.rowconfigure(0, weight=1)

        cols = ("abbreviation", "expansion", "description")
        self._tree = ttk.Treeview(
            outer, columns=cols, show="headings",
            selectmode="browse", style="Dark.Treeview",
        )

        self._tree.heading("abbreviation", text="ABBREVIATION")
        self._tree.heading("expansion",    text="EXPANSION")
        self._tree.heading("description",  text="DESCRIPTION")

        self._tree.column("abbreviation", width=150, minwidth=100, anchor="w")
        self._tree.column("expansion",    width=420, minwidth=200, anchor="w")
        self._tree.column("description",  width=180, minwidth=100, anchor="w")

        vsb = ttk.Scrollbar(outer, orient="vertical",
                             command=self._tree.yview,
                             style="Dark.Vertical.TScrollbar")
        self._tree.configure(yscrollcommand=vsb.set)

        self._tree.grid(row=0, column=0, sticky="nsew", padx=(0, 0))
        vsb.grid(row=0, column=1, sticky="ns")

        # Tag alternating rows
        self._tree.tag_configure("odd",  background=SURFACE)
        self._tree.tag_configure("even", background=SURFACE2)
        self._tree.tag_configure("abbr_col", foreground=ACCENT)

        self._tree.bind("<Double-1>", lambda _: self._edit())
        self._tree.bind("<Return>",   lambda _: self._edit())
        self._tree.bind("<Delete>",   lambda _: self._delete())

        # Empty-state label (shown when no snippets match search)
        self._empty_lbl = tk.Label(
            outer, text="No snippets found",
            bg=SURFACE, fg=MUTED, font=_fnt(13),
        )

    def _build_statusbar(self) -> None:
        bar = tk.Frame(self._root, bg=PANEL, padx=16, pady=7)
        bar.pack(fill="x")

        self._count_lbl = tk.Label(
            bar, text="", bg=PANEL, fg=MUTED, font=_fnt(10))
        self._count_lbl.pack(side="left")

        tk.Label(bar,
                 text="~/. textexpand/snippets.json",
                 bg=PANEL, fg=BORDER, font=_fnt(10)).pack(side="right")

    # ── List management ───────────────────────────────────────────────

    def _refresh_list(self) -> None:
        q = self._search_var.get().lower()
        self._tree.delete(*self._tree.get_children())
        count = 0
        for abbr, data in sorted(self._sm.get_all().items()):
            exp  = data.get("expansion", "")
            desc = data.get("description", "")
            if q and q not in abbr.lower() \
                  and q not in exp.lower() \
                  and q not in desc.lower():
                continue
            display = exp.replace("\n", "  ↵  ").replace("\t", "→")
            if len(display) > 68:
                display = display[:65] + "…"
            tag = "even" if count % 2 == 0 else "odd"
            self._tree.insert("", "end",
                               values=(abbr, display, desc),
                               tags=(tag,))
            count += 1

        noun = "snippet" if count == 1 else "snippets"
        self._count_lbl.config(text=f"{count} {noun}")

        if count == 0:
            self._empty_lbl.place(relx=0.5, rely=0.5, anchor="center")
        else:
            self._empty_lbl.place_forget()

    def _selected_abbr(self) -> str:
        sel = self._tree.selection()
        return self._tree.item(sel[0])["values"][0] if sel else ""

    # ── CRUD ──────────────────────────────────────────────────────────

    def _add(self) -> None:
        dlg = SnippetDialog(self._root)
        if dlg.result:
            self._sm.add_or_update(*dlg.result)
            self._refresh_list()

    def _edit(self) -> None:
        abbr = self._selected_abbr()
        if not abbr:
            messagebox.showinfo("No Selection",
                                "Select a snippet to edit.")
            return
        data = self._sm.get(abbr) or {}
        dlg = SnippetDialog(self._root, abbr,
                            data.get("expansion", ""),
                            data.get("description", ""))
        if dlg.result:
            new_abbr, expansion, desc = dlg.result
            if new_abbr != abbr:
                self._sm.delete(abbr)
            self._sm.add_or_update(new_abbr, expansion, desc)
            self._refresh_list()

    def _delete(self) -> None:
        abbr = self._selected_abbr()
        if not abbr:
            messagebox.showinfo("No Selection",
                                "Select a snippet to delete.")
            return
        if messagebox.askyesno("Delete Snippet",
                               f"Permanently delete  '{abbr}' ?",
                               parent=self._root):
            self._sm.delete(abbr)
            self._refresh_list()

    # ── Toggle ────────────────────────────────────────────────────────

    def _toggle_expander(self) -> None:
        self._exp.enabled = not self._exp.enabled
        self._update_status_ui()

    def _update_status_ui(self) -> None:
        if self._exp.enabled:
            self._pill_frame.config(bg=GREEN)
            self._pill_lbl.config(text="● Active",
                                  bg=GREEN, fg="#003322")
            self._toggle_btn.update_text("Pause")
        else:
            self._pill_frame.config(bg=AMBER)
            self._pill_lbl.config(text="● Paused",
                                  bg=AMBER, fg="#3D2000")
            self._toggle_btn.update_text("Resume")

    # ── Show / hide ───────────────────────────────────────────────────

    def show(self) -> None:
        self._root.deiconify()
        self._root.lift()
        self._root.focus_force()
        self._refresh_list()

    def hide(self) -> None:
        self._root.withdraw()


# ── TextExpandApp ─────────────────────────────────────────────────────────────

class TextExpandApp:
    """Bootstraps all components and runs the event loop."""

    def __init__(self) -> None:
        from snippet_manager import SnippetManager
        from variables import VariableProcessor
        from expander import TextExpander

        self._sm  = SnippetManager()
        self._vp  = VariableProcessor()
        self._exp = TextExpander(self._sm, self._vp)

        self._root = tk.Tk()
        self._root.withdraw()
        self._vp.set_root(self._root)
        self._root.protocol("WM_DELETE_WINDOW", self._on_close)

        self._settings = SettingsWindow(self._root, self._sm, self._exp)
        self._tray: Optional["pystray.Icon"] = None

    def run(self) -> None:
        ok = self._exp.start()
        if not ok:
            self._show_permission_error()
        self._setup_tray()
        try:
            self._root.mainloop()
        finally:
            self._exp.stop()
            if self._tray:
                try:
                    self._tray.stop()
                except Exception:
                    pass

    def _setup_tray(self) -> None:
        # pystray + tkinter = SIGABRT on macOS (AppKit main-thread conflict).
        if _IS_MAC or not _HAS_PYSTRAY or not _HAS_PIL:
            self._settings.show()
            return

        icon_img = _make_icon_image(enabled=True)

        def on_open(_icon, _item):
            self._root.after(0, self._settings.show)

        def on_toggle(_icon, _item):
            def _do():
                self._exp.enabled = not self._exp.enabled
                self._settings._update_status_ui()
            self._root.after(0, _do)

        def on_quit(_icon, _item):
            _icon.stop()
            self._root.after(0, self._root.quit)

        menu = pystray.Menu(
            _Item("TextExpand", lambda *_: None, enabled=False),
            pystray.Menu.SEPARATOR,
            _Item("Open Settings",         on_open),
            _Item("Toggle Enabled/Paused", on_toggle),
            pystray.Menu.SEPARATOR,
            _Item("Quit", on_quit),
        )
        self._tray = pystray.Icon(
            "TextExpand", icon_img, "TextExpand — running", menu)
        try:
            self._tray.run_detached()
        except AttributeError:
            threading.Thread(target=self._tray.run, daemon=True).start()
        except Exception as exc:
            print(f"[TextExpand] Tray icon unavailable: {exc}")
            self._settings.show()

    def _on_close(self) -> None:
        if not _IS_MAC and _HAS_PYSTRAY and self._tray:
            self._settings.hide()
        else:
            self._root.quit()

    def _show_permission_error(self) -> None:
        msg = "TextExpand could not start the keyboard listener.\n\n"
        if _IS_MAC:
            msg += (
                "macOS requires Accessibility permission:\n"
                "  System Settings → Privacy & Security → Accessibility\n"
                "  → enable Terminal (or your Python interpreter).\n\n"
                "Restart the app after granting permission."
            )
        else:
            msg += (
                "On Windows, try running as Administrator,\n"
                "or check that security software is not blocking\n"
                "global keyboard hooks."
            )
        messagebox.showerror("TextExpand — Permission Required", msg)
