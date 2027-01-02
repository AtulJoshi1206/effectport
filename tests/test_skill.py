import re
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

import effectport
from effectport.changes import read
from effectport.record import describe
from effectport.skill import Skill, learn
from effectport.verify import verify
from toy import create

NAME, EMAIL = "clients.name", "clients.email"
WORK, COUNT, PRICE = "invoice_items.description", "invoice_items.quantity", "invoice_items.unit_price"
NUMBER = "invoices.number"


def fill(role, name, value):
    return dict(do="fill", role=role, name=name, value=value)


def click(role, name, place=""):
    return {"do": "click", "role": role, "name": name, **({"in": place} if place else {})}


class SkillCase(unittest.TestCase):
    """Skills learned from changes to a database with 300 clients and 600 invoices."""

    options = {}

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "app.db"
        create(self.db, self.options)

    def run_sql(self, script, values=()):
        """Do something to the database and return it before and after."""
        before = read(self.db)
        with closing(sqlite3.connect(self.db)) as con:
            for part in script.split(";"):
                con.execute(part, values[:part.count("?")])
                values = values[part.count("?"):]
            con.commit()
        return before, read(self.db)

    def learn(self, steps, script, values=(), text=""):
        return learn(describe(steps, *self.run_sql(script, values), text=text, mail=0))

    # Three tasks. Each is shown once, as steps on a screen and what they did.

    ADD = "INSERT INTO clients(name,email,updated_at) VALUES(?,?,datetime('now'))"

    def add(self):
        return self.learn([click("link", "New client"), fill("textbox", "Name", "Ada Pottery"),
                           fill("textbox", "Email", "ada@x.example"), click("button", "Create client")],
                          self.ADD, ["Ada Pottery", "ada@x.example"])

    DRAFT = ("INSERT INTO invoices(number,status,client_id,total) VALUES(?,?,?,?);"
             "INSERT INTO invoice_items(invoice_id,description,quantity,unit_price) "
             "VALUES((SELECT max(id) FROM invoices),?,?,?)")

    def draft(self):
        return self.learn([dict(do="select", role="combobox", name="Client", value="Tide Bakery North"),
                           fill("textbox", "Work", "Paint van"), fill("spinbutton", "Quantity", "3"),
                           fill("textbox", "Price", "125"), click("button", "Save draft")],
                          self.DRAFT, ["INV-0601", "draft", 5, 375, "Paint van", 3, 125], text="INV-0601 Draft $375.00")

    TRASH = "UPDATE invoices SET deleted_at=datetime('now'), updated_at=datetime('now') WHERE id=?"

    def trash(self):
        row = 'row "INV-0600 Orchard Press West Shop sign Draft $4,240.00"'
        return self.learn([click("link", "INV-0600", row), click("button", "Delete")], self.TRASH, [600])


class ExtractTests(SkillCase):
    def test_add(self):
        skill = self.add()
        self.assertEqual(skill.effects, [{"op": "add", "table": "clients", "set": {
            NAME: {"input": NAME}, EMAIL: {"input": EMAIL}}}])

    def test_draft(self):
        skill = self.draft()
        lines, bill = sorted(skill.effects, key=lambda effect: effect["table"])
        self.assertEqual(bill["set"], {
            "invoices.status": {"is": "draft"}, "invoices.client_id": {"record": {NAME: NAME}},
            "invoices.total": {"product": [COUNT, PRICE]}})
        self.assertEqual(lines["set"], {
            "invoice_items.invoice_id": {"new": "invoices"}, WORK: {"input": WORK}, COUNT: {"input": COUNT},
            PRICE: {"input": PRICE}})
        self.assertIn(NUMBER, skill.unexplained)

    def test_trash(self):
        [effect] = self.trash().effects
        self.assertEqual(effect["set"], {"invoices.deleted_at": {"marked": True}})
        self.assertEqual(effect["where"], {
            NUMBER: {"input": NUMBER}, NAME: {"input": NAME}, "invoices.total": {"input": "invoices.total"},
            WORK: {"input": WORK}, "invoices.status": {"is": "draft"}})

    def test_unexplained_edit_is_never_a_match(self):
        skill = self.learn([click("link", "Edit", 'row "Tide Bakery North accounts@tide-bakery-north.example"'),
                            click("button", "Assign phone")], "UPDATE clients SET phone='555-0147' WHERE id=5")
        self.assertEqual(skill.effects[0]["also"], ["clients.phone"])
        states = self.run_sql("UPDATE clients SET phone='555-0199' WHERE id=6")
        result = verify(skill, {NAME: "Granite Bakery North"}, *states, mail=0)
        self.assertEqual((result.verdict, result.report.unknown), ("unknown", ("clients.phone",)))

    def test_old_value_does_not_say_which_record(self):
        row = 'row "Tide Bakery North accounts@tide-bakery-north.example Edit"'
        skill = self.learn([click("link", "Edit", row), fill("textbox", "Email", "new@x.example")],
                           "UPDATE clients SET email='new@x.example' WHERE id=5")
        self.assertEqual(list(skill.inputs), [NAME, EMAIL])
        self.assertEqual(skill.effects[0]["where"], {NAME: {"input": NAME}})
        self.assertEqual(skill.effects[0]["set"], {EMAIL: {"input": EMAIL}})

    def test_contract_can_be_saved_and_identified(self):
        skill = self.draft()
        path = self.db.with_name("skill.json")
        skill.save(path)
        self.assertEqual(Skill.load(path), skill)
        before = skill.fingerprint()
        skill.steps.clear()
        self.assertEqual(skill.fingerprint(), before)
        skill.effects[0]["set"].popitem()
        self.assertNotEqual(skill.fingerprint(), before)

    def test_library_knows_no_task(self):
        """The contracts above cannot come from the code if the code never names them."""
        folder = Path(effectport.__file__).parent
        for name in ("skill.py", "verify.py", "changes.py"):
            code = re.sub(r'""".*?"""|#[^\n]*', "", (folder / name).read_text(encoding="utf-8"), flags=re.S)
            self.assertNotRegex(code.lower(), r"invoice|client|customer|draft|delete|trash|status", name)


class ReuseTests(SkillCase):
    """Each skill judges a second run that used other values."""

    def test_add(self):
        skill = self.add()
        states = self.run_sql(self.ADD, ["Bo Glass", "bo@y.example"])
        given = {NAME: "Bo Glass", EMAIL: "bo@y.example"}
        self.assertEqual(verify(skill, given, *states, mail=0).verdict, "match")
        wrong = verify(skill, {**given, EMAIL: "other@y.example"}, *states, mail=0)
        self.assertEqual(wrong.report.changed, (EMAIL,))

    def test_draft(self):
        skill = self.draft()
        given = {NAME: "Granite Bakery North", WORK: "Sign", COUNT: "4", PRICE: "210.50"}
        good = ["INV-0602", "draft", 6, 842, "Sign", 4, 210.5]
        for change, expected in [(None, ()), ((1, "sent"), ("invoices.status",)), ((3, 843), ("invoices.total",)),
                                 ((2, 7), (f"invoices.client_id: {NAME}",)), ((4, "Sing"), (WORK,))]:
            with self.subTest(change=change):
                values = list(good)
                if change:
                    values[change[0]] = change[1]
                result = verify(skill, given, *self.run_sql(self.DRAFT, values), mail=0)
                self.assertEqual(result.report.changed, expected)
                self.assertEqual(result.verdict, "mismatch" if change else "match")

    def test_trash(self):
        skill = self.trash()
        states = self.run_sql(self.TRASH, [597])
        self.assertEqual(verify(skill, {NUMBER: "INV-0597"}, *states, mail=0).verdict, "match")
        gone = self.run_sql("DELETE FROM invoice_items WHERE invoice_id=594; DELETE FROM invoices WHERE id=594")
        result = verify(skill, {NUMBER: "INV-0594"}, *gone, mail=0)
        self.assertEqual(result.report.changed, ("invoices.updated",))
        self.assertEqual(result.report.unexpected, ("invoice_items.removed", "invoices.removed"))

    def test_state_that_was_not_demonstrated_is_unknown(self):
        result = verify(self.trash(), {NUMBER: "INV-0598"}, *self.run_sql(self.TRASH, [598]), mail=0)
        self.assertEqual((result.verdict, result.report.unknown), ("unknown", ("record.invoices.status",)))
        self.assertIn("'sent'", result.reasons()[0])

    def test_one_skill_does_not_accept_another_task(self):
        given = {NAME: "Bo Glass", EMAIL: "bo@y.example"}
        skill = self.add()
        self.assertEqual(verify(skill, given, *self.run_sql(self.TRASH, [597]), mail=0).verdict, "mismatch")

    def test_search_index(self):
        """An index may repeat what was saved. It may not hide anything else."""
        skill, given = self.add(), {NAME: "Bo Glass", EMAIL: "bo@y.example"}
        for text, verdict in [("Bo Glass bo@y.example", "match"), ("client Bo Glass", "match"),
                              ("queued mail to everyone", "unknown")]:
            with self.subTest(text=text):
                self.setUp()
                states = self.run_sql(self.ADD + ";INSERT INTO search VALUES(?)", ["Bo Glass", "bo@y.example", text])
                result = verify(skill, given, *states, mail=0)
                self.assertEqual(result.verdict, verdict, result.reasons())
                if verdict == "match":
                    self.assertIn("search", result.report.ignored)

    def test_index_that_cannot_be_read_is_unknown(self):
        skill, given = self.add(), {NAME: "Bo Glass", EMAIL: "bo@y.example"}
        self.run_sql("CREATE VIRTUAL TABLE hidden_queue USING fts5(body, content='')")
        states = self.run_sql(self.ADD + ";INSERT INTO hidden_queue(rowid, body) VALUES(1, 'queued')", ["Bo Glass", "bo@y.example"])
        self.assertIn("table.hidden_queue", verify(skill, given, *states, mail=0).report.unknown)

    def test_hidden_password_is_never_claimed(self):
        self.run_sql("ALTER TABLE clients ADD COLUMN password_hash")
        skill = self.learn([click("link", "Edit", 'row "Tide Bakery North accounts@tide-bakery-north.example"')],
                           "UPDATE clients SET password_hash='made-up-hash' WHERE id=5")
        self.assertNotIn("made-up-hash", str(skill.to_dict()))
        self.assertEqual(skill.effects[0]["also"], ["clients.password_hash"])

    def test_mail(self):
        skill, given = self.add(), {NAME: "Bo Glass", EMAIL: "bo@y.example"}
        states = self.run_sql(self.ADD, ["Bo Glass", "bo@y.example"])
        self.assertEqual(verify(skill, given, *states).report.unknown, ("smtp.added",))
        self.assertEqual(verify(skill, given, *states, mail=1).report.changed, ("smtp.added",))

    def test_bad_requests_are_refused(self):
        states = self.run_sql("UPDATE clients SET phone=1 WHERE id=1")
        draft = {NAME: "Tide Bakery North", WORK: "Sign", COUNT: "4", PRICE: "10"}
        for skill, given in [(self.add(), {NAME: "Bo"}), (self.trash(), {}), (self.trash(), {"number": "INV-1"}),
                             (self.draft(), {**draft, PRICE: "ten"}), (Skill(steps=[]), {})]:
            with self.subTest(given=given), self.assertRaises(ValueError):
                verify(skill, given, *states, mail=0)


if __name__ == "__main__":
    unittest.main()
