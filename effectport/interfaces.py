"""Read-only UI evidence from caller-owned sessions."""
from .observe import Effects


def browser(page, selectors):
    """Read visible text via synchronous Playwright. Missing or ambiguous is unknown."""
    result = Effects({})
    for field, selector in selectors.items():
        target = page.locator(selector)
        result[field] = (target.inner_text(timeout=1000)
                         if target.count() == 1 and target.is_visible() else None)
    return result


def desktop(session, selectors):
    """Use an existing WebDriver-compatible desktop session with native locators."""
    result = Effects({})
    for field, (strategy, locator) in selectors.items():
        elements = session.find_elements(strategy, locator)
        result[field] = (elements[0].text
                         if len(elements) == 1 and elements[0].is_displayed() else None)
    return result


def tk_desktop(window, selectors):
    """Read named, mapped text widgets inside a caller-owned Tk application."""
    from tkinter import TclError

    def descend(parent):
        for child in parent.winfo_children():
            if child.winfo_toplevel() == window:
                yield child
                yield from descend(child)

    def read(widget):
        if not widget.winfo_viewable():
            return None
        options = widget.keys()
        if "show" in options and widget.cget("show"):
            return None
        if "text" in options:
            return str(widget.cget("text"))
        return None

    indexed = {}
    for widget in descend(window):
        indexed.setdefault(widget.winfo_name(), []).append(widget)
    result = Effects({})
    for field, name in selectors.items():
        items = indexed.get(name, [])
        try:
            result[field] = read(items[0]) if len(items) == 1 else None
        except TclError:
            result[field] = None
    return result
