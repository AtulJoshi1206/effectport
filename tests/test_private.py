import json
import os
import sqlite3
import stat
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from effectport.private import CHANGED, HIDDEN, Guard, sensitive_name
from effectport.record import Recorder, Recording
from effectport.replay import verify_insert
from test_record import needs_browser

# Made up for these tests. The card number is the public test number of the card networks.
SECRET, CARD, HASH = "Synthetic-pass-9", "4242 4242 4242 4242", "$2b$12$madeupmadeupmadeupmadeu"


class NameTests(unittest.TestCase):
    def test_names(self):
        for name in ("password", "user_password", "passwordHash", "API key", "api_key", "session_token", "csrfToken",
                     "salt", "CVV", "Card number", "iban", "client_secret", "sessions", "PIN"):
            self.assertTrue(sensitive_name(name), name)
        for name in ("email", "name", "invoice_number", "shipping", "compass", "pinned", "total", "key", "passenger",
                     "author", "description", "hash", "tokenised_at", "secretary"):
            self.assertFalse(sensitive_name(name), name)


class GuardTests(unittest.TestCase):
    def test_a_hidden_value_still_says_whether_it_changed(self):
        guard = Guard()
        old = dict(id=1, name="Ada", password="one")
        self.assertEqual(guard.row(dict(old, name="Bo"), old), dict(id=1, name="Bo", password=HIDDEN))
        self.assertEqual(guard.row(dict(old, password="two"), old)["password"], CHANGED)
        self.assertEqual(guard.row(dict(old, password=None), old)["password"], CHANGED)
        self.assertEqual(guard.row(dict(old, password="x"), dict(old, password=None))["password"], CHANGED)
        self.assertIsNone(guard.row(dict(old, password=None))["password"])

    def test_values_are_recognised_by_shape(self):
        for value in (HASH, CARD, CARD.replace(" ", ""), "eyJhbGciOiJI.eyJzdWIiOiIx.c2ln", "-----BEGIN RSA PRIVATE KEY-----",
                      "sk_live_madeupmadeup", b"$argon2id$v=19$made"):
            self.assertEqual(Guard().row({"note": value}), {"note": HIDDEN}, value)
        for value in ("INV-2027-0060", "a47c0e310de5e7e759215121e52e5747", "2027-01-01 16:35:57", 1798821357288,
                      "+1 555 0142 0142", "1326.00", "0000000000000000", "4242 4242 4242 4241"):
            self.assertEqual(Guard().row({"note": value}), {"note": value}, value)

    def test_typed_secret_is_found_anywhere(self):
        guard = Guard([SECRET, "abc"])
        self.assertEqual(guard.row({"log": f'{{"p":"{SECRET}"}}', "other": "abc"}), {"log": HIDDEN, "other": "abc"})
        self.assertEqual(guard.step(dict(do="click", role="link", name=f"Use {SECRET}"))["name"], f"Use {HIDDEN}")
        self.assertEqual(guard.step(dict(do="fill", name="API key", value="k1")), dict(do="fill", name="API key", secret=True))


class RecordingTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "app.db"
        self.sql("CREATE TABLE users(id INTEGER PRIMARY KEY, name, login_password);"
                 "CREATE TABLE notes(id INTEGER PRIMARY KEY, user_id REFERENCES users(id), body, api_token);"
                 f"INSERT INTO users VALUES(1,'Ada','{HASH}'); INSERT INTO notes VALUES(1,1,'hello','made-up-token')")

    def sql(self, script):
        with closing(sqlite3.connect(self.db)) as con:
            con.executescript(script)

    def record(self, script, typed=()):
        recorder = Recorder(Mock(), self.db, mail=lambda: 0)
        recorder.screen = Mock()
        recorder.screen.text.return_value = ""
        recorder.start()
        for value in typed:
            recorder._add(dict(do="fill", role="textbox", name="Password", secret=True, value="", hide=value))
        self.sql(script)
        path = self.db.with_name("recording.json")
        recorder.stop(0).save(path)
        return path

    def test_nothing_private_reaches_the_file(self):
        path = self.record(f"INSERT INTO users VALUES(2,'Bo','{SECRET}'); UPDATE users SET name='Cy' WHERE id=1;"
                           f"INSERT INTO notes VALUES(2,2,'welcome {SECRET}','second-token')", [SECRET])
        text = path.read_text(encoding="utf-8")
        for value in (SECRET, HASH, "made-up-token", "second-token"):
            self.assertNotIn(value, text)
        for value in ("Bo", "Cy", "notes", '"user_id": 2'):
            self.assertIn(value, text)
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

    def test_changed_password_is_still_a_change(self):
        [change] = json.loads(self.record("UPDATE users SET login_password='other' WHERE id=1").read_text())["changes"]
        self.assertEqual((change["before"]["login_password"], change["after"]["login_password"]), (HIDDEN, CHANGED))

    def test_secret_used_as_a_key(self):
        self.sql("CREATE TABLE sessions(token TEXT PRIMARY KEY, seen)")
        self.assertNotIn("made-up-session", self.record("INSERT INTO sessions VALUES('made-up-session', 1)").read_text())

    def test_hidden_value_is_missing_evidence(self):
        evidence = Recording.load(self.record("INSERT INTO users VALUES(3,'Di','x1')"))
        self.assertEqual(verify_insert(evidence, "users", {"name": "Di"}).verdict, "match")
        report = verify_insert(evidence, "users", {"name": "Di", "login_password": "x1"})
        self.assertEqual((report.verdict, report.unknown), ("unknown", ("field.login_password",)))


@needs_browser
class ShownPasswordTests(unittest.TestCase):
    def test_show_password_button_and_marked_fields(self):
        from effectport.screen import browser
        from toy import Server
        with TemporaryDirectory() as folder, Server(folder) as app, browser(app.origin) as page:
            recorder = Recorder(page, app.db)
            recorder.screen.open("/")
            recorder.start()
            page.evaluate("""document.body.insertAdjacentHTML('beforeend', `<label>Login <input id=p type=password></label>
                <button onclick="p.type='text'">Show</button><label>Code <input autocomplete=one-time-code></label>
                <label>City <input></label>`)""")
            for label, text in (("Login", SECRET), ("Code", "731942"), ("City", "Leeds")):
                page.get_by_label(label).click()
                page.keyboard.type(text[:5])
                if label == "Login":
                    page.get_by_role("button", name="Show").click()
                    page.get_by_label(label).click()
                    page.keyboard.press("End")
                page.keyboard.type(text[5:])
            recording = recorder.stop(0)
        text = json.dumps(vars(recording), default=repr)
        self.assertNotIn(SECRET, text)
        self.assertNotIn("731942", text)
        self.assertIn("Leeds", text)


if __name__ == "__main__":
    unittest.main()
