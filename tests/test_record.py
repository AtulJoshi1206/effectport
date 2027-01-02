import os
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from effectport.changes import diff, read
from effectport.record import Recording
from effectport.skill import learn

try:
    import playwright  # noqa: F401
    BROWSER = True
except ImportError:
    BROWSER = False
# The integration job sets this, so a missing browser there is a failure, not a skip.
needs_browser = unittest.skipUnless(BROWSER or os.getenv("EFFECTPORT_BROWSER"), "Needs the browser extra")


class ChangeTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "test.db"
        self.sql("CREATE TABLE people(id INTEGER PRIMARY KEY, name); CREATE TABLE notes(text);"
                 "CREATE TABLE tags(a, b, label, PRIMARY KEY(a, b)) WITHOUT ROWID;"
                 "CREATE VIRTUAL TABLE find USING fts5(text);"
                 "INSERT INTO people VALUES(1,'Ada'),(2,'Bo'); INSERT INTO notes VALUES('x'),('x');"
                 "INSERT INTO tags VALUES(1,2,'old')")

    def sql(self, script):
        with closing(sqlite3.connect(self.db)) as con:
            con.executescript(script)

    def changes(self, script):
        before = read(self.db)
        self.sql(script)
        return [(c.op, c.table, c.key, c.columns) for c in diff(before, read(self.db))]

    def test_edit_is_one_update(self):
        self.assertEqual(self.changes("UPDATE people SET name='Cy' WHERE id=2"),
                         [("update", "people", (2,), ("name",))])

    def test_add_and_remove(self):
        self.assertEqual(self.changes("DELETE FROM people WHERE id=1; INSERT INTO people VALUES(3,'Di')"),
                         [("remove", "people", (1,), ()), ("add", "people", (3,), ())])

    def test_tables_without_an_id(self):
        self.assertEqual(self.changes("UPDATE notes SET text='y' WHERE rowid=2; UPDATE tags SET label='new'"),
                         [("update", "notes", (2,), ("text",)), ("update", "tags", (1, 2), ("label",))])

    def test_change_of_storage_type_is_a_change(self):
        self.sql("INSERT INTO people VALUES(4, 1)")
        self.assertEqual(self.changes("UPDATE people SET name=1.0 WHERE id=4"),
                         [("update", "people", (4,), ("name",))])

    def test_search_index_is_listed_not_read(self):
        self.assertEqual(self.changes("INSERT INTO find VALUES('hello')"), [])
        state = read(self.db)
        self.assertIn("find", state.derived)
        self.assertNotIn("find_content", state)
        self.assertEqual(list(state.search["find"].values()), [("hello",)])

    def test_new_and_dropped_tables(self):
        self.assertEqual(self.changes("DROP TABLE notes; CREATE TABLE more(id)"),
                         [("create", "more", (), ()), ("drop", "notes", (), ())])


class LearnTests(unittest.TestCase):
    """Pure tests of how a recording becomes a skill."""

    def recording(self, name, email):
        return Recording(
            steps=[dict(do="click", role="link", name="Clients"),
                   dict(do="fill", role="textbox", name="Name", value=name),
                   dict(do="fill", role="textbox", name="Email", value=email),
                   dict(do="click", role="button", name="Save")],
            changes=[dict(op="add", table="clients", key=[9], before=None, after=dict(id=9, name=name, email=email))])

    def test_other_values_give_the_same_skill(self):
        one, two = learn(self.recording("Ada Ltd", "a@x.example")), learn(self.recording("Bo Inc", "b@y.example"))
        self.assertEqual(one.steps, two.steps)
        self.assertEqual(one.steps[1]["value"], "{clients.name}")
        self.assertNotIn("Ada", str(one.steps))

    def test_value_that_no_record_holds_keeps_its_label(self):
        recording = self.recording("Ada Ltd", "a@x.example")
        recording.steps[1] = dict(do="fill", role="textbox", name="Coupon", value="SPRING")
        self.assertEqual(learn(recording).steps[1]["value"], "{Coupon}")

    def test_money_kept_in_cents(self):
        skill = learn(Recording(
            steps=[dict(do="fill", role="textbox", name="Price", value="125.50")],
            changes=[dict(op="add", table="lines", key=[1], before=None, after=dict(id=1, price=12550))]))
        self.assertEqual(skill.steps[0]["value"], "{lines.price}")

    def test_password_is_never_kept(self):
        skill = learn(Recording(steps=[dict(do="fill", role="textbox", name="Password", secret=True)], changes=[]))
        self.assertEqual(skill.steps[0]["value"], "{password}")
        self.assertEqual(skill.inputs, {})


@needs_browser
class RecorderTests(unittest.TestCase):
    """Real clicks and keys in a real browser, on a made-up app with 300 clients."""

    def record(self, act, *, accept=False, **options):
        from effectport.record import Recorder
        from effectport.screen import browser
        from toy import Server
        with TemporaryDirectory() as folder, Server(folder, **options) as app, browser(app.origin) as page:
            recorder = Recorder(page, app.db, accept_confirmations=accept)
            recorder.screen.open("/")
            recorder.start()
            act(page)
            return recorder.stop(wait=0)

    @staticmethod
    def add(name, email):
        def act(page):
            page.get_by_role("link", name="Clients").click()
            page.get_by_role("link", name="New client").click()
            page.get_by_label("Name").click()
            page.keyboard.type(name)
            page.keyboard.press("Tab")
            page.keyboard.type(email)
            page.get_by_role("button", name="Create client").click()
        return act

    @staticmethod
    def delete(number):
        def act(page):
            page.get_by_role("link", name="Invoices").click()
            page.get_by_role("link", name=number).click()
            page.get_by_role("button", name="Delete").first.click()
            if page.get_by_role("dialog").count():
                page.get_by_role("dialog").get_by_role("button", name="Delete").click()
        return act

    def test_names_come_from_the_screen(self):
        recording = self.record(self.add("Northgate Pottery", "hello@northgate.example"))
        self.assertEqual([(s["do"], s["role"], s["name"], s.get("value")) for s in recording.steps], [
            ("click", "link", "Clients", None), ("click", "link", "New client", None),
            ("fill", "textbox", "Name", "Northgate Pottery"),
            ("fill", "textbox", "Email", "hello@northgate.example"),
            ("click", "button", "Create client", None)])
        self.assertEqual([(c["op"], c["table"]) for c in recording.changes],
                         [("add", "audit_log"), ("add", "clients")])

    def test_different_recordings_give_different_skills(self):
        first = learn(self.record(self.add("Northgate Pottery", "hello@northgate.example")))
        again = learn(self.record(self.add("Ridge Joinery", "office@ridge.example")))
        other = learn(self.record(self.delete("INV-0600")))
        self.assertEqual(first.steps, again.steps)
        self.assertNotEqual(first.steps, other.steps)
        self.assertEqual(list(first.inputs), ["clients.name", "clients.email"])
        self.assertIn("invoices.number", other.inputs)
        self.assertEqual(other.steps[1]["name"], "{invoices.number}")

    def test_confirm_box_is_part_of_the_step(self):
        dismissed = self.record(self.delete("INV-0600"), confirm=True)
        self.assertFalse(dismissed.steps[-1].get("accept"))
        self.assertFalse(dismissed.changes)
        recording = self.record(self.delete("INV-0600"), confirm=True, accept=True)
        self.assertEqual(recording.steps[-1]["name"], "Delete")
        self.assertTrue(recording.steps[-1]["accept"])
        self.assertIn(("update", "invoices"), [(c["op"], c["table"]) for c in recording.changes])

    def test_search_choice_and_password(self):
        def act(page):
            page.goto("/clients")
            page.get_by_label("Search").click()
            page.keyboard.type("Maple")
            page.keyboard.press("Enter")
            page.wait_for_url("**q=Maple*")
            page.goto("/invoices/new")
            page.get_by_label("Client").focus()
            page.keyboard.type("Tide Cycles South")
            page.keyboard.press("Tab")
            page.evaluate("document.body.insertAdjacentHTML('beforeend', "
                          "'<label>Secret <input type=password></label><label><input type=checkbox>Agree</label>')")
            page.get_by_label("Secret").click()
            page.keyboard.type("hunter2")
            page.get_by_text("Agree").click()
            # A script pressing a button is not a person pressing it.
            page.evaluate("document.querySelector('button[value=draft]').dispatchEvent(new Event('click'))")
        recording = self.record(act)
        steps = [(s["do"], s["role"], s["name"], s.get("value", s.get("key"))) for s in recording.steps]
        self.assertEqual(steps, [
            ("fill", "searchbox", "Search", "Maple"), ("press", "searchbox", "Search", "Enter"),
            ("select", "combobox", "Client", "Tide Cycles South"),
            ("fill", "textbox", "Secret", None), ("click", "checkbox", "Agree", None)])
        self.assertTrue(recording.steps[3]["secret"])
        self.assertNotIn("hunter2", str(vars(recording)))

    def test_page_cannot_reach_anything_else(self):
        from effectport.screen import browser
        from toy import Server
        with TemporaryDirectory() as folder, Server(folder) as app, Server(folder) as other, \
                browser(app.origin) as page:
            page.goto("/")
            ask = "(url) => fetch(url, {mode: 'no-cors'}).then(() => 'reached', () => 'blocked')"
            self.assertEqual(page.evaluate(ask, app.origin + "/health"), "reached")
            self.assertEqual(page.evaluate(ask, other.origin + "/health"), "blocked")
            self.assertEqual(page.evaluate(ask, "https://example.com"), "blocked")


if __name__ == "__main__":
    unittest.main()
