"""Read-only evidence from caller-owned GTK, AppKit and Win32 windows."""
from collections import defaultdict

from .observe import Effects


def _read(entries, selectors):
    found = defaultdict(list)
    for identifier, value in entries:
        found[identifier].append(value)
    return Effects({key: found[name][0] if len(found[name]) == 1 else None
                    for key, name in selectors.items()})


def gtk_labels(window, selectors):
    """GTK 3. Match Gtk.Label widgets by widget name."""
    from gi.repository import Gtk

    def walk(widget):
        if not widget.get_mapped():
            return
        if isinstance(widget, Gtk.Label):
            yield widget.get_name(), widget.get_text()
        if isinstance(widget, Gtk.Container):
            for child in widget.get_children():
                yield from walk(child)
    return _read(walk(window), selectors)


def appkit_labels(window, selectors):
    """AppKit. Match non-editable, non-secure text fields by identifier."""
    from AppKit import NSTextField, NSSecureTextField

    def walk(view):
        if view.isHiddenOrHasHiddenAncestor():
            return
        if (isinstance(view, NSTextField) and not isinstance(view, NSSecureTextField)
                and not view.isEditable() and view.identifier()):
            yield str(view.identifier()), str(view.stringValue())
        for child in view.subviews():
            yield from walk(child)
    return _read(walk(window.contentView()) if window.isVisible() else (), selectors)


def win32_labels(hwnd, selectors):
    """Win32. Match visible STATIC child controls by integer ID in this process."""
    import os
    import win32gui
    import win32process
    if win32process.GetWindowThreadProcessId(hwnd)[1] != os.getpid():
        raise ValueError("Supply a window owned by this process")
    entries = []
    def collect(child, _):
        if win32gui.IsWindowVisible(child) and win32gui.GetClassName(child).lower() == "static":
            entries.append((win32gui.GetDlgCtrlID(child), win32gui.GetWindowText(child)))
        return True
    if win32gui.IsWindowVisible(hwnd):
        win32gui.EnumChildWindows(hwnd, collect, None)
    return _read(entries, selectors)
