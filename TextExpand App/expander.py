"""
expander.py — Global keyboard listener and expansion engine.

Design notes
------------
* pynput listens to every keypress system-wide (no admin required, but
  macOS needs Accessibility permission for the running process).
* Characters are accumulated in a rolling buffer.  On a trigger key
  (Space / Enter / Tab) the buffer is checked against known abbreviations.
* Expansion is performed in a worker thread so the listener is never blocked.
* The expanded text is delivered via clipboard-paste (Cmd+V / Ctrl+V) rather
  than character-by-character typing, which works reliably across all apps.
* The original clipboard is restored 600 ms after pasting.
* Modifier-key tracking prevents ctrl-key shortcuts from polluting the buffer.
"""

import platform
import threading
import time
from typing import Optional

import pyperclip
from pynput import keyboard
from pynput.keyboard import Controller, Key


# Keys that reset the buffer (cursor movement, Escape).
_RESET_KEYS = frozenset({
    Key.left, Key.right, Key.up, Key.down,
    Key.home, Key.end, Key.page_up, Key.page_down,
    Key.esc, Key.delete,
    Key.f1, Key.f2, Key.f3, Key.f4, Key.f5,
    Key.f6, Key.f7, Key.f8, Key.f9, Key.f10, Key.f11, Key.f12,
})

# Keys that trigger an expansion check.
_TRIGGER_KEYS = frozenset({Key.space, Key.enter, Key.tab})

# Modifier keys — while any are held the buffer must not grow.
_MODIFIER_KEYS = frozenset({
    Key.ctrl, Key.ctrl_l, Key.ctrl_r,
    Key.cmd, Key.cmd_l, Key.cmd_r,
    Key.alt, Key.alt_l, Key.alt_r,
})

_IS_MAC = platform.system() == "Darwin"

# Maximum characters kept in the rolling buffer.
_MAX_BUFFER = 64


class TextExpander:
    """
    Global keyboard listener that detects and expands abbreviations.

    Parameters
    ----------
    snippet_manager : SnippetManager
    variable_processor : VariableProcessor
    """

    def __init__(self, snippet_manager, variable_processor) -> None:
        self.snippet_manager = snippet_manager
        self.variable_processor = variable_processor
        self.enabled: bool = True

        self._controller = Controller()
        self._lock = threading.Lock()
        self._buffer: str = ""
        self._modifiers: set = set()
        self._expanding: bool = False  # Prevents re-entrant expansion.
        self._listener: Optional[keyboard.Listener] = None

    # ------------------------------------------------------------------ #
    # Lifecycle                                                            #
    # ------------------------------------------------------------------ #

    def start(self) -> bool:
        """
        Start the keyboard listener.  Returns True on success.
        On macOS the calling process needs Accessibility permission.
        """
        try:
            self._listener = keyboard.Listener(
                on_press=self._on_press,
                on_release=self._on_release,
            )
            self._listener.daemon = True
            self._listener.start()
            return True
        except Exception as exc:
            print(f"[TextExpand] Could not start keyboard listener: {exc}")
            return False

    def stop(self) -> None:
        """Stop the keyboard listener."""
        if self._listener and self._listener.running:
            self._listener.stop()

    # ------------------------------------------------------------------ #
    # Keyboard callbacks (run on the pynput listener thread)              #
    # ------------------------------------------------------------------ #

    def _on_press(self, key) -> None:
        # Never process while mid-expansion (would pick up our own backspaces).
        if self._expanding or not self.enabled:
            return

        # Track modifier state.
        if key in _MODIFIER_KEYS:
            self._modifiers.add(key)
            return

        # Suppress buffer growth while any modifier is held (Ctrl+C, Cmd+V…).
        if self._modifiers:
            return

        # --- Character keys ---
        try:
            char = key.char
            if char:
                with self._lock:
                    self._buffer += char
                    if len(self._buffer) > _MAX_BUFFER:
                        self._buffer = self._buffer[-_MAX_BUFFER:]
            return
        except AttributeError:
            pass  # Special key — handled below.

        # --- Special keys ---
        if key == Key.backspace:
            with self._lock:
                self._buffer = self._buffer[:-1]

        elif key in _RESET_KEYS:
            with self._lock:
                self._buffer = ""

        elif key in _TRIGGER_KEYS:
            with self._lock:
                snapshot = self._buffer
                self._buffer = ""

            if snapshot:
                threading.Thread(
                    target=self._try_expand,
                    args=(snapshot,),
                    daemon=True,
                ).start()

    def _on_release(self, key) -> None:
        self._modifiers.discard(key)

    # ------------------------------------------------------------------ #
    # Expansion logic (run on a worker thread)                            #
    # ------------------------------------------------------------------ #

    def _try_expand(self, buffer: str) -> None:
        match = self.snippet_manager.match(buffer)
        if not match:
            return

        abbr, raw_expansion = match
        self._expanding = True
        try:
            # Pass snippet metadata so the fill-in dialog can show a useful header.
            snippet_data = self.snippet_manager.get(abbr) or {}
            self.variable_processor.set_snippet_meta(
                name=snippet_data.get("description", ""),
                abbr=abbr,
            )
            # Process variables (may show a dialog — blocks until dismissed).
            expansion = self.variable_processor.process(raw_expansion)
            if expansion is None:
                return  # User cancelled the fill-in dialog.

            # Brief pause so the trigger key has time to land in the target app.
            time.sleep(0.08)

            # Delete the typed abbreviation; the trigger character stays.
            self._backspace(len(abbr))

            # Paste the expansion via clipboard.
            self._paste(expansion)

        except Exception as exc:
            print(f"[TextExpand] Expansion error for '{abbr}': {exc}")
        finally:
            self._expanding = False

    def _backspace(self, count: int) -> None:
        """Send *count* backspace keystrokes with a short inter-key delay."""
        for _ in range(count):
            self._controller.press(Key.backspace)
            self._controller.release(Key.backspace)
            time.sleep(0.008)

    def _paste(self, text: str) -> None:
        """
        Place *text* in the clipboard, send the OS paste shortcut, then
        restore the original clipboard contents asynchronously.
        """
        # Save the current clipboard so we can restore it afterward.
        try:
            original = pyperclip.paste()
        except Exception:
            original = ""

        try:
            pyperclip.copy(text)
            time.sleep(0.05)  # Let the clipboard settle.

            if _IS_MAC:
                self._controller.press(Key.cmd)
                self._controller.press("v")
                self._controller.release("v")
                self._controller.release(Key.cmd)
            else:
                self._controller.press(Key.ctrl)
                self._controller.press("v")
                self._controller.release("v")
                self._controller.release(Key.ctrl)

            # Give the target app time to consume the paste before we restore.
            time.sleep(0.15)

        except Exception as exc:
            print(f"[TextExpand] Paste error: {exc}")

        finally:
            def _restore() -> None:
                time.sleep(0.6)
                try:
                    pyperclip.copy(original)
                except Exception:
                    pass

            threading.Thread(target=_restore, daemon=True).start()
