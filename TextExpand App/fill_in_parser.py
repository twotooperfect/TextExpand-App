"""
fill_in_parser.py — Parse, identify, and substitute fill-in field tokens.

Supported syntax
----------------
{{Field Name}}                      single-line text input
{{ml:Field Name}}                   multi-line textarea
{{menu:Field Name|Opt1|Opt2|...}}   dropdown / popup menu
{{opt:Section Label|body text}}     optional section (checkbox)
{{datepick:Field Name}}             calendar date picker
{{date}}, {{time}}, {{clipboard}}… built-in auto-macros (pass through)

The tokenizer handles nested {{…}} inside opt bodies.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

# Built-in macro names that are NOT fill-in fields.
BUILTINS: frozenset = frozenset({
    "date", "date_short", "date_iso", "time", "time_24",
    "datetime", "day", "month", "year", "clipboard", "show_at_top",
})


# ── Tokenizer ─────────────────────────────────────────────────────────────────

def _tokenize(content: str) -> List[Tuple[str, int, int]]:
    """
    Return a flat list of (token_str, start, end) for every top-level
    {{…}} block in *content*.  Nested {{…}} inside opt bodies are NOT
    returned here—they are handled recursively by parse_fields().
    """
    tokens: List[Tuple[str, int, int]] = []
    i = 0
    n = len(content)
    while i < n:
        if content[i : i + 2] == "{{":
            depth = 1
            j = i + 2
            while j < n and depth > 0:
                if content[j : j + 2] == "{{":
                    depth += 1
                    j += 2
                elif content[j : j + 2] == "}}":
                    depth -= 1
                    j += 2
                else:
                    j += 1
            tokens.append((content[i:j], i, j))
            i = j
        else:
            i += 1
    return tokens


# ── Parser ────────────────────────────────────────────────────────────────────

def parse_fields(
    content: str,
    _seen: Optional[set] = None,
    _parent_opt: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Return an ordered list of unique fill-in field descriptors in *content*.

    Each descriptor dict has at minimum:
        type       : 'single' | 'multiline' | 'menu' | 'optional' | 'datepick'
        name       : str
        parent_opt : str | None  (name of the opt section this is nested under)

    Additional keys per type:
        single / multiline → default: str
        menu               → options: List[str], default: str
        optional           → body: str (raw body, may contain nested {{…}})
        datepick           → fmt: str
    """
    if _seen is None:
        _seen = set()

    fields: List[Dict[str, Any]] = []

    for token_str, _start, _end in _tokenize(content):
        inner = token_str[2:-2]  # strip {{ }}

        if inner.startswith("ml:"):
            name = inner[3:].strip()
            if name and name not in _seen:
                _seen.add(name)
                fields.append({
                    "type": "multiline",
                    "name": name,
                    "default": "",
                    "parent_opt": _parent_opt,
                })

        elif inner.startswith("menu:"):
            rest = inner[5:]
            parts = rest.split("|")
            name = parts[0].strip()
            options = [p.strip() for p in parts[1:] if p.strip()]
            if name and name not in _seen:
                _seen.add(name)
                fields.append({
                    "type": "menu",
                    "name": name,
                    "options": options,
                    "default": options[0] if options else "",
                    "parent_opt": _parent_opt,
                })

        elif inner.startswith("opt:"):
            rest = inner[4:]
            pipe = rest.find("|")
            if pipe < 0:
                continue
            label = rest[:pipe].strip()
            body  = rest[pipe + 1 :]
            if label and label not in _seen:
                _seen.add(label)
                fields.append({
                    "type":       "optional",
                    "name":       label,
                    "body":       body,
                    "default":    False,
                    "parent_opt": _parent_opt,
                })
            # Recurse into body — nested fields belong to this opt.
            nested = parse_fields(body, _seen, label)
            fields.extend(nested)

        elif inner.startswith("datepick:"):
            name = inner[9:].strip()
            if name and name not in _seen:
                _seen.add(name)
                fields.append({
                    "type":       "datepick",
                    "name":       name,
                    "fmt":        "%B %d, %Y",
                    "parent_opt": _parent_opt,
                })

        else:
            # Could be a plain single-line field or a built-in macro.
            # Reject anything with : or | (malformed / unrecognised prefix).
            if ":" in inner or "|" in inner:
                continue
            name = inner.strip()
            if not name or name.lower() in BUILTINS:
                continue
            if name not in _seen:
                _seen.add(name)
                fields.append({
                    "type":       "single",
                    "name":       name,
                    "default":    "",
                    "parent_opt": _parent_opt,
                })

    return fields


def has_fill_ins(content: str) -> bool:
    """Return True iff *content* contains at least one fill-in field."""
    return bool(parse_fields(content))


# ── Substitute ────────────────────────────────────────────────────────────────

def substitute(content: str, values: Dict[str, str]) -> str:
    """
    Replace every fill-in token in *content* with the value from *values*.

    Built-in macros ({{date}} etc.) are left untouched for VariableProcessor.

    For optional sections, *values[label]* should already be the rendered
    body string (or '' to omit the section).  The caller (FillInDialog) is
    responsible for rendering opt bodies before calling this function.
    """
    tokens = _tokenize(content)
    if not tokens:
        return content

    parts: List[str] = []
    prev = 0

    for token_str, start, end in tokens:
        parts.append(content[prev:start])
        inner = token_str[2:-2]

        if inner.startswith("ml:"):
            name = inner[3:].strip()
            parts.append(values.get(name, token_str))

        elif inner.startswith("menu:"):
            name = inner[5:].split("|")[0].strip()
            parts.append(values.get(name, token_str))

        elif inner.startswith("opt:"):
            rest = inner[4:]
            pipe = rest.find("|")
            if pipe >= 0:
                label = rest[:pipe].strip()
                parts.append(values.get(label, ""))
            else:
                parts.append(token_str)

        elif inner.startswith("datepick:"):
            name = inner[9:].strip()
            parts.append(values.get(name, token_str))

        else:
            name = inner.strip()
            if name.lower() in BUILTINS:
                parts.append(token_str)  # leave for VariableProcessor
            else:
                parts.append(values.get(name, token_str))

        prev = end

    parts.append(content[prev:])
    return "".join(parts)


# ── Highlighting helpers ──────────────────────────────────────────────────────

def token_tag(token_str: str) -> str:
    """Return the highlight tag name for a given token string."""
    inner = token_str[2:-2]
    if inner.startswith("opt:"):
        return "hl_opt"
    if inner.startswith("menu:"):
        return "hl_menu"
    if inner.startswith("datepick:"):
        return "hl_datepick"
    if inner.startswith("ml:"):
        return "hl_ml"
    name = inner.strip()
    if name.lower() in BUILTINS:
        return "hl_builtin"
    return "hl_single"
