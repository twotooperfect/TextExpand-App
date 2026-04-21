"""
variables.py — Built-in variable resolution and fill-in dispatch.

Built-in variables (case-insensitive, spaces → underscores):
  {{date}}          April 20, 2026
  {{date_short}}    04/20/2026
  {{date_iso}}      2026-04-20
  {{time}}          02:30 PM
  {{time_24}}       14:30
  {{datetime}}      April 20, 2026 at 02:30 PM
  {{day}}           Sunday
  {{month}}         April
  {{year}}          2026
  {{clipboard}}     current clipboard contents

Any {{Field Name}} / {{ml:…}} / {{menu:…}} / {{opt:…}} / {{datepick:…}}
opens the comprehensive FillInDialog on the main thread before pasting.
"""

import re
import threading
from datetime import datetime
from typing import Dict, List, Optional


# Map normalised key → callable that returns the value at expansion time.
BUILTIN_VARS: Dict[str, "Callable[[], str]"] = {
    "date":       lambda: datetime.now().strftime("%B %d, %Y"),
    "date_short": lambda: datetime.now().strftime("%m/%d/%Y"),
    "date_iso":   lambda: datetime.now().strftime("%Y-%m-%d"),
    "time":       lambda: datetime.now().strftime("%I:%M %p"),
    "time_24":    lambda: datetime.now().strftime("%H:%M"),
    "datetime":   lambda: datetime.now().strftime("%B %d, %Y at %I:%M %p"),
    "day":        lambda: datetime.now().strftime("%A"),
    "month":      lambda: datetime.now().strftime("%B"),
    "year":       lambda: datetime.now().strftime("%Y"),
}

_VAR_PATTERN = re.compile(r"\{\{([^}]+)\}\}")


def _normalise(name: str) -> str:
    return name.strip().lower().replace(" ", "_")


class VariableProcessor:
    """
    Processes {{variable}} tokens in expansion text.

    Flow
    ----
    1. If content contains fill-in fields (new syntax), open FillInDialog.
    2. Substitute fill-in values into the text.
    3. Resolve remaining built-in macros ({{date}}, {{clipboard}}, etc.).
    """

    def __init__(self) -> None:
        self._root = None
        # Optional metadata passed from expander for a richer dialog header.
        self._snippet_name:  str = ""
        self._snippet_abbr:  str = ""

    def set_root(self, root) -> None:
        self._root = root

    def set_snippet_meta(self, name: str = "", abbr: str = "") -> None:
        self._snippet_name = name
        self._snippet_abbr = abbr

    def process(self, text: str) -> Optional[str]:
        """
        Return the fully processed expansion string, or None if cancelled.
        """
        from fill_in_parser import has_fill_ins, substitute

        # ── Step 1: fill-in fields ─────────────────────────────────
        if has_fill_ins(text):
            values = self._prompt_fill_in_form(text)
            if values is None:
                return None          # user cancelled
            text = substitute(text, values)

        # ── Step 2: built-in macros ────────────────────────────────
        tokens = _VAR_PATTERN.findall(text)
        if not tokens:
            return text

        clipboard_value: Optional[str] = None
        if any(_normalise(t) == "clipboard" for t in tokens):
            try:
                import pyperclip
                clipboard_value = pyperclip.paste()
            except Exception:
                clipboard_value = ""

        def replace(match: re.Match) -> str:
            tok = match.group(1)
            key = _normalise(tok)
            if key == "clipboard":
                return clipboard_value or ""
            if key in BUILTIN_VARS:
                return BUILTIN_VARS[key]()
            return match.group(0)   # unknown — leave as-is

        return _VAR_PATTERN.sub(replace, text)

    # ── Internal ──────────────────────────────────────────────────────

    def _prompt_fill_in_form(self, content: str) -> Optional[Dict[str, str]]:
        """Open FillInDialog on the main thread; block until closed."""
        if self._root is None:
            # Headless fallback — return empty defaults so expansion works.
            from fill_in_parser import parse_fields
            return {f["name"]: str(f.get("default", ""))
                    for f in parse_fields(content)}

        result_box: Dict = {"values": None}
        done = threading.Event()

        name  = self._snippet_name
        abbr  = self._snippet_abbr

        def _show() -> None:
            from fill_in_dialog import FillInDialog
            dlg = FillInDialog(
                self._root, content,
                snippet_name=name,
                snippet_abbr=abbr,
            )
            result_box["values"] = dlg.result
            done.set()

        self._root.after(0, _show)
        done.wait(timeout=120)
        return result_box["values"]
