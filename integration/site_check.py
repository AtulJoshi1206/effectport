"""Smoke-test the offline playground and compare every example with the SDK."""
import os
from functools import partial
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from threading import Thread
from pathlib import Path
from playwright.sync_api import sync_playwright
from effectport import compare

root = Path(__file__).resolve().parents[1]/"site"
handler = partial(SimpleHTTPRequestHandler, directory=str(root))
with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server, sync_playwright() as play:
    Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/"
    browser = play.chromium.launch(executable_path=os.getenv("CHROMIUM"))
    page = browser.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    for width in (390, 1366):
        page.set_viewport_size({"width":width,"height":900})
        page.goto(url)
        rows = page.evaluate("examples")
        assert len(rows) == 30
        for row in rows:
            page.select_option("#task", row["task"])
            page.select_option("#scenario", row["case"])
            assert page.inner_text("#verdict").lower() == compare(row["expected"], row["observed"]).verdict
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.click("#reset")
        assert page.inner_text("#verdict") == "MISMATCH"
        with page.expect_download() as download:
            page.click("#export")
        assert download.value.suggested_filename == "effectport-case.json"
        assert not errors, errors
    browser.close()
    server.shutdown()
