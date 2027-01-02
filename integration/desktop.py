"""Exercise the installed library against a live, caller-owned Tk window."""
import tkinter as tk

from effectport import tk_desktop

window = tk.Tk()
try:
    status = tk.Label(window, name="status", text="Draft")
    status.pack()
    tk.Label(window, name="hidden", text="Do not read")
    for _ in range(2):
        frame = tk.Frame(window)
        frame.pack()
        tk.Label(frame, name="duplicate", text="One").pack()
    child = tk.Toplevel(window)
    tk.Label(child, name="status", text="Other window").pack()
    window.update()
    keys = ("status", "hidden", "missing", "duplicate")
    observed = tk_desktop(window, {k: k for k in keys})
    assert observed == dict(status="Draft", hidden=None, missing=None, duplicate=None), observed
    status.configure(text="Paid")
    window.update()
    assert tk_desktop(window, {"state":"status"}) == {"state":"Paid"}
finally:
    window.destroy()
