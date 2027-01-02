"""Read and use a web page through a caller-owned synchronous Playwright page.

Frames and closed shadow roots are not read.
"""
from contextlib import contextmanager
from pathlib import Path
from shutil import which
from time import monotonic

SCRIPT = Path(__file__).with_name("screen.js").read_text(encoding="utf-8")
KEYS = ("Enter", "Escape", "Tab", "ArrowDown", "ArrowUp", "Space")


class StepError(Exception):
    """A step that could not be carried out. The page may or may not have changed."""


class Screen:
    def __init__(self, page, *, budget=9000, timeout=4000):
        self.page, self.budget, self.timeout = page, budget, timeout
        self.accept = False
        self.asked = ""
        self.pending = set()
        page.on("request", self._started)
        page.on("requestfinished", lambda request: self.pending.discard(request))
        page.on("requestfailed", lambda request: self.pending.discard(request))
        page.add_init_script(SCRIPT)
        page.on("dialog", self._dialog)
        self._call("() => 0")

    def _started(self, request):
        # Streams and beacons can stay open for as long as the page does.
        if request.resource_type not in ("eventsource", "websocket", "media", "ping", "image", "font"):
            self.pending.add(request)

    def _dialog(self, dialog):
        # A browser confirm box blocks the page, so it has to be answered at once.
        # It is refused unless the step said otherwise, and its text is kept.
        self.asked = dialog.message
        dialog.accept() if (self.accept and dialog.type == "confirm") or dialog.type == "alert" else dialog.dismiss()

    def _call(self, script, argument=None):
        """Evaluate after making sure the reader is present in this document."""
        for attempt in range(20):
            try:
                if not self.page.evaluate("() => !!window.__effectport"):
                    self.page.evaluate(SCRIPT)
                return self.page.evaluate(script, argument)
            except Exception as error:  # The document was replaced while we read it.
                if attempt == 19 or not any(word in str(error) for word in ("context", "navigat")):
                    raise
                self.page.wait_for_timeout(100)

    def open(self, path):
        self.page.goto(path)
        self.settle()

    def settle(self, quiet=180, limit=6000, empty=2500):
        """Wait until requests have finished and the page has stopped changing.

        The quiet time starts now. A page reacts a moment after a click, so the quiet
        before it says nothing. A page with nothing to use on it is still loading, up
        to `empty` milliseconds.
        """
        begin = monotonic()
        while monotonic() < begin + limit / 1000:
            self.page.wait_for_timeout(40)
            still, usable = self._call("() => [window.__effectport.quiet(), "
                                       "!!document.querySelector('a[href],button,input,select,textarea,[role=button]')]")
            waited = 1000 * (monotonic() - begin)
            if min(still, waited) >= quiet and not self.pending and (usable or waited >= empty):
                return True
        return False

    def look(self):
        """Describe what is on screen. Numbers refer to elements until the next look."""
        self.settle()
        return self._call("(n) => window.__effectport.look(n)", self.budget)

    def text(self, seen=None):
        seen = seen or self.look()
        lines = [f"Page: {seen['title']} at {seen['path']}"]
        if seen["dialog"]:
            lines.append(f"A dialog is open: {seen['dialog']}. Only it can be used.")
        lines += seen["lines"]
        if seen["hidden"]:
            lines.append(f"({seen['hidden']} more lines not shown)")
        return "\n".join(lines)

    def find(self, step, *, strict=False):
        """Numbers of the elements that match a saved step's role, name and place."""
        self.settle()
        return self._call("([s, strict]) => window.__effectport.find(s, strict)", [step, strict])

    def do(self, what, ref=None, *, value="", key="", accept=False):
        """Carry out one step and return a description of the element that was used."""
        self.accept, self.asked = accept, ""
        element, used = None, {"role": "", "name": "", "in": ""}
        if ref is not None:
            element = self.page.evaluate_handle(
                "(i) => window.__effectport && window.__effectport.refs[i - 1]", ref).as_element()
            if element is None:
                raise StepError(f"No element {ref} on this screen")
            used = self._call("(i) => window.__effectport.describe(window.__effectport.refs[i - 1])", ref)
        if element is None and what != "press":
            raise StepError("Name an element")
        try:
            if what == "click":
                # Styled checkboxes hide the real input, so use its label instead.
                shown = element.is_visible()
                target = element if shown else element.evaluate_handle("(e) => e.labels[0]").as_element()
                target.click(timeout=self.timeout)
            elif what == "fill":
                element.fill(value, timeout=self.timeout)
            elif what == "select":
                element.select_option(label=value, timeout=self.timeout)
            elif what == "press":
                if key not in KEYS:
                    raise StepError(f"Unsupported key {key!r}")
                element.press(key, timeout=self.timeout) if element else self.page.keyboard.press(key)
            else:
                raise StepError(f"Unsupported step {what!r}")
        except StepError:
            raise
        except Exception as error:
            raise StepError(str(error).split("\n")[0][:200]) from None
        self.settle()
        return {"do": what, **{k: used.get(k, "") for k in ("role", "name", "in")},
                **({"value": value} if what in ("fill", "select") else {}),
                **({"key": key} if what == "press" else {}),
                **({"accept": True} if accept else {})}


@contextmanager
def browser(origin, *, headless=True, channel="chrome", storage=None):
    """Open a page that can reach the given origin and nothing else."""
    from urllib.parse import urlsplit
    from playwright.sync_api import sync_playwright

    host = urlsplit(origin).netloc
    with sync_playwright() as play:
        # Everything but the app goes to a proxy on a closed port, including
        # requests Playwright cannot intercept such as those from workers.
        executable = None
        if channel == "chrome" and not which("google-chrome") and which("chromium"):
            executable, channel = which("chromium"), None
        options = dict(
            executable_path=executable, channel=channel, headless=headless,
            proxy={"server": "http://127.0.0.1:9", "bypass": f"<-loopback>,{host}"},
            args=["--disable-background-networking", "--disable-sync", "--no-first-run",
                  "--disable-component-update", "--force-webrtc-ip-handling-policy=disable_non_proxied_udp"])
        for left in (2, 1, 0):
            try:
                engine = play.chromium.launch(**options)
                break
            except Exception:  # It can crash while starting when several open at once. Nothing has been done yet.
                if not left:
                    raise
        try:
            context = engine.new_context(base_url=origin, storage_state=storage, locale="en-US",
                                         timezone_id="UTC", viewport={"width": 1280, "height": 900})
            context.set_default_timeout(8000)
            yield context.new_page()
        finally:
            engine.close()
