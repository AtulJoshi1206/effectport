"""Test real platform widgets without access to other applications."""
import sys
from effectport import appkit_labels, gtk_labels, win32_labels


def check(read, change, hide):
    assert read() == {"state":"Draft", "missing":None}, read()
    change()
    assert read() == {"state":"Paid", "missing":None}, read()
    hide()
    assert read() == {"state":None, "missing":None}, read()


if sys.platform == "win32":
    import win32con as c
    import win32gui as w
    window = w.CreateWindow("STATIC", "Test", c.WS_OVERLAPPEDWINDOW | c.WS_VISIBLE,
                            30, 30, 240, 120, 0, 0, 0, None)
    try:
        label = w.CreateWindow("STATIC", "Draft", c.WS_CHILD | c.WS_VISIBLE,
                               0, 0, 120, 40, window, 101, 0, None)
        check(lambda: win32_labels(window, {"state":101, "missing":102}),
              lambda: w.SetWindowText(label, "Paid"), lambda: w.ShowWindow(label, c.SW_HIDE))
    finally:
        w.DestroyWindow(window)
elif sys.platform == "darwin":
    from AppKit import NSApplication, NSWindow, NSTextField, NSBackingStoreBuffered, NSWindowStyleMaskTitled
    app = NSApplication.sharedApplication()
    window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
        ((20, 20), (240, 120)), NSWindowStyleMaskTitled, NSBackingStoreBuffered, False)
    window.setReleasedWhenClosed_(False)
    try:
        label = NSTextField.labelWithString_("Draft")
        label.setIdentifier_("status")
        label.sizeToFit()
        window.contentView().addSubview_(label)
        window.orderFrontRegardless()
        check(lambda: appkit_labels(window, {"state":"status", "missing":"absent"}),
              lambda: label.setStringValue_("Paid"), lambda: label.setHidden_(True))
    finally:
        window.close()
elif sys.platform.startswith("linux"):
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk
    window = Gtk.Window()
    try:
        label = Gtk.Label(label="Draft")
        label.set_name("status")
        window.add(label)
        window.show_all()
        check(lambda: gtk_labels(window, {"state":"status", "missing":"absent"}),
              lambda: label.set_text("Paid"), label.hide)
    finally:
        window.destroy()
else:
    raise RuntimeError("Unsupported platform")
