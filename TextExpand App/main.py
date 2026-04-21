"""
main.py — TextExpand entry point.

Run with:
    python main.py
"""

import sys


def _check_python() -> None:
    if sys.version_info < (3, 8):
        sys.exit("TextExpand requires Python 3.8 or later.")


def _check_deps() -> None:
    missing = []
    for pkg in ("pynput", "pyperclip", "pystray", "PIL"):
        try:
            __import__(pkg)
        except ImportError:
            missing.append(pkg if pkg != "PIL" else "Pillow")
    if missing:
        print("Missing dependencies:", ", ".join(missing))
        print("Install them with:  pip install -r requirements.txt")
        sys.exit(1)


def main() -> None:
    _check_python()
    _check_deps()

    from gui import TextExpandApp
    TextExpandApp().run()


if __name__ == "__main__":
    main()
