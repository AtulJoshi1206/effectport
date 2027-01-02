from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from effectport.record import Recorder
from effectport.screen import browser
from test_record import needs_browser
from toy import Server


class Privacy(unittest.TestCase):
    def test_live_display(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from effectport.record import _tell
        text = StringIO()
        with redirect_stdout(text):
            _tell([dict(do="fill", name="API key", value="fake-api")], 0)
        self.assertNotIn("fake-api", text.getvalue())

    @needs_browser
    def test_reveal_before_typing(self):
        with TemporaryDirectory() as folder, Server(folder) as app, browser(app.origin) as page:
            rec = Recorder(page, app.db)
            rec.screen.open("/")
            page.evaluate("""() => {
                document.body.innerHTML = `<input aria-label="Account" id="p" type="password">
                    <button onclick="document.getElementById('p').type='text'">Show password</button>
                    <label>API key<input></label>`;
            }""")
            rec.start()
            page.get_by_role("button", name="Show password").click()
            self.assertEqual(page.locator("#p").get_attribute("type"),"text")
            page.locator("#p").fill("fake-revealed")
            page.get_by_label("API key").fill("fake-api")
            result = rec.stop(0)
            path = Path(folder)/"record.json"
            result.save(path)
            self.assertNotIn("fake-",path.read_text())
            fills = [s for s in result.steps if s["do"]=="fill"]
            self.assertEqual(len(fills),2)
            self.assertTrue(all(s.get("secret") and not s.get("value") for s in fills))

    @needs_browser
    def test_transient_password_type(self):
        with TemporaryDirectory() as folder, Server(folder) as app, browser(app.origin) as page:
            rec = Recorder(page, app.db)
            rec.screen.open("/")
            rec.start()
            page.evaluate("""() => {
                const f = document.createElement('input');
                f.setAttribute('aria-label','Account');
                document.body.append(f);
                f.type = 'password';
                f.type = 'text';
            }""")
            page.get_by_label("Account").fill("fake-flip")
            result = rec.stop(0)
            self.assertTrue(result.steps[-1]["secret"])
            self.assertNotIn("fake-flip",str(result.steps))
