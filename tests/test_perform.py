import json
import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from effectport import mapping, perform
from effectport.changes import read
from effectport.claude import Claude, ModelError, Reply, answer
from effectport.skill import learn
from effectport.verify import Profile, verify
from test_record import needs_browser
from test_skill import EMAIL, NAME, SkillCase
from toy import NAMES, create


class Fake:
    """Stands in for a model. Gives prepared answers and keeps what it was asked."""

    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def __call__(self, system, prompt):
        self.asked.append(prompt)
        given = self.answers.pop(0)
        given = given(prompt) if callable(given) else given
        return Reply(given if isinstance(given, str) else json.dumps(given), 0.1, 0.001, 10)


class AnswerTests(unittest.TestCase):
    def test_a_bad_reply_is_asked_again_once_and_paid_for(self):
        model = Fake("I think so", 'Sure! {"n": 2}')
        found, replies = answer(model, "", "Q", lambda data: data["n"])
        self.assertEqual((found, len(replies)), (2, 2))
        self.assertIn("could not be used", model.asked[1])
        with self.assertRaises(ModelError):
            answer(Fake("no", "no"), "", "Q", lambda data: data)

    def test_command_that_is_missing_or_fails(self):
        with self.assertRaises(ModelError):
            Claude(command="no-such-command")("", "Q")
        with self.assertRaises(ModelError):
            Claude(command="false")("", "Q")


class MappingTests(SkillCase):
    """A skill from design "a" is matched to design "b", which has other tables, names and units."""

    GOOD = {"tables": {"clients": "customers"}, "columns": {NAME: "customers.full_name", EMAIL: "customers.contact_email"},
            "cents": [], "words": {}, "log": ["audit_log", "outbox", "customers", "made_up"]}

    def setUp(self):
        super().setUp()
        other = TemporaryDirectory()
        self.addCleanup(other.cleanup)
        self.target = Path(other.name) / "b.db"
        create(self.target, {"design": "b"})

    def test_only_real_places_are_accepted(self):
        state, skill = read(self.target), self.add()
        for change in ({"tables": {"clients": "people"}}, {"columns": {NAME: "customers.nickname"}},
                       {"columns": {NAME: "customers.full_name", EMAIL: "customers.full_name"}}):
            with self.subTest(change=change), self.assertRaises(ModelError):
                mapping.ask(skill, state, Fake({**self.GOOD, **change}, {**self.GOOD, **change}))

    def test_a_model_cannot_set_aside_what_matters(self):
        profile, _ = mapping.ask(self.add(), read(self.target), Fake(self.GOOD))
        self.assertEqual(profile.log, ["audit_log"])

    def test_an_empty_app_can_be_matched(self):
        create(self.target.with_name("empty.db"), {"design": "b", "people": 0, "bills": 0})
        state = read(self.target.with_name("empty.db"))
        self.assertIn("customers (0 records): id integer, full_name text, contact_email text", mapping.tables(state))
        profile, _ = mapping.ask(self.add(), state, Fake(self.GOOD))
        self.assertEqual(profile.columns[NAME], "customers.full_name")

    def test_only_a_log_can_be_set_aside(self):
        """Even if a model says so. Something that matters could be written to any other table."""
        for name, log in [("audit_log", True), ("InvoiceEvents", True), ("change_history", True), ("activity", True),
                          ("credit_notes", False), ("catalog", False), ("email_log", False), ("payment_events", False),
                          ("journal", False), ("comments", False), ("outbox", False)]:
            self.assertEqual(mapping.is_log(name), log, name)

    def test_a_translated_state_is_never_a_match(self):
        """A model that reads "draft" as "sent" would let a finalised invoice pass."""
        skill = self.draft()
        given = {NAME: "Granite Bakery North", "invoice_items.description": "Sign", "invoice_items.quantity": "4",
                 "invoice_items.unit_price": "10"}
        sent = ["INV-0602", "sent", 6, 40, "Sign", 4, 10]
        home = Profile.home(skill)
        for stored, word, verdict in [("sent", "sent", "unknown"), ("DRAFT", "DRAFT", "match"), ("draft", "draft", "match"),
                                      ("sent", "draft", "mismatch")]:
            with self.subTest(stored=stored, word=word):
                home.words = {"invoices.status": {"draft": word}}
                sent[1] = stored
                result = verify(skill, given, *self.run_sql(self.DRAFT, sent), home, mail=0)
                self.assertEqual(result.verdict, verdict, result.reasons())

    def test_private_values_are_not_shown_to_the_model(self):
        self.run_sql("CREATE TABLE users(id INTEGER PRIMARY KEY, name, password_hash);"
                     "INSERT INTO users VALUES(1,'Ada','made-up-hash')")
        text = mapping.tables(read(self.db))
        self.assertIn("Ada", text)
        self.assertNotIn("made-up-hash", text)

    def test_by_name(self):
        profile = mapping.by_name(self.add(), read(self.target))
        self.assertEqual(profile.tables, {"clients": "customers"})
        self.assertEqual(profile.columns[EMAIL], "customers.contact_email")
        self.assertEqual(profile.log, ["audit_log"])


def see(prompt, role, name, row=""):
    return int(re.search(rf'\[(\d+)\] {role} "{re.escape(name)}[^\n]*{re.escape(row)}', prompt)[1])


def script(*steps, claim={"done": True}):
    """A model that finds controls by number on each screen it is shown, as a real one must."""
    def turn(part):
        return lambda prompt: {"steps": [
            {"do": do, "ref": see(prompt, role, name, extra.pop("row", "")), **extra}
            for do, role, name, extra in [(*item[:3], dict(item[3])) for item in part]]}
    return Fake(*[turn(part) for part in steps], claim)


@needs_browser
class ActingTests(unittest.TestCase):
    """A skill shown in design "a" is done in design "b", on a real screen with 300 customers."""

    PLACES = {"tables": {"clients": "customers", "invoices": "bills", "invoice_items": "bill_lines"},
              "columns": {"clients.name": "customers.full_name", "clients.email": "customers.contact_email"},
              "cents": [], "words": {}, "log": ["audit_log"]}

    @classmethod
    def setUpClass(cls):
        from test_record import RecorderTests
        cls.skill = learn(RecorderTests().record(RecorderTests.add("Northgate Pottery", "hello@northgate.example")))

    def go(self, act, **options):
        from effectport.screen import Screen, browser
        from toy import Server
        with TemporaryDirectory() as folder, Server(folder, design="b", **options) as app, browser(app.origin) as page:
            screen = Screen(page)
            screen.open("/")
            before = read(app.db)
            run = act(screen)
            page.wait_for_timeout(200)
            after = read(app.db)
        profile, _ = mapping.ask(self.skill, before, Fake(self.PLACES))
        return run, verify(self.skill, self.given, before, after, profile, mail=0)

    given = {"clients.name": "Fern Optics", "clients.email": "desk@fern.example"}


    OPEN = [("click", "link", "Customers", {})], [("click", "link", "Add customer", {})]

    def form(self, name="Fern Optics", button="Add to address book"):
        return [("fill", "textbox", "Full name", {"value": name}),
                ("fill", "textbox", "Contact email", {"value": "desk@fern.example"}), ("click", "button", button, {})]

    def act(self, model):
        return lambda screen: perform.by_model(screen, model, perform.taught("add client", self.skill, self.given),
                                               self.given.values())

    def test_done_in_another_design(self):
        run, result = self.go(self.act(script(*self.OPEN, self.form())))
        self.assertEqual((run.said, result.verdict), ("done", "match"), result.reasons())
        self.assertEqual((run.calls, round(run.cost, 3), run.invented), (4, 0.004, []))

    def test_a_claim_without_a_change_is_a_mismatch(self):
        run, result = self.go(self.act(Fake({"done": True, "why": "I added the client"})))
        self.assertEqual((run.said, result.verdict, result.report.changed), ("done", "mismatch", ("clients.added",)))

    def test_an_app_that_only_says_saved(self):
        run, result = self.go(self.act(script(*self.OPEN, self.form())), pretend=True)
        self.assertEqual((run.said, result.verdict), ("done", "mismatch"))

    def test_invented_value_is_noted_and_caught(self):
        run, result = self.go(self.act(script(*self.OPEN, self.form("Fern Optical"))))
        self.assertEqual(run.invented, [{"name": "Full name", "value": "Fern Optical"}])
        self.assertEqual(result.report.changed, ("clients.name",))

    def test_a_step_that_fails_is_reported_back(self):
        model = Fake({"steps": [{"do": "click", "ref": 999}]}, {"stuck": "nothing to press"})
        run, result = self.go(self.act(model))
        self.assertEqual((run.said, len(run.failed), result.verdict), ("stuck", 1, "mismatch"))
        self.assertIn("did not work", model.asked[1])

    def test_it_stops(self):
        model = Fake(*[{"steps": [{"do": "press", "key": "Tab"}]}] * 3)
        run, _ = self.go(lambda screen: perform.by_model(screen, model, "x", [], turns=3))
        self.assertEqual((run.said, run.calls), ("stopped", 3))

    def test_by_names(self):
        run, result = self.go(lambda screen: perform.by_names(screen, self.skill, self.given))
        self.assertEqual(run.calls, 0)
        self.assertIn(result.verdict, ("match", "mismatch"))
        self.assertEqual(run.said == "done", not run.failed)

    def test_plain_request_says_nothing_of_the_skill(self):
        text = perform.request("add client", self.skill, self.given)
        self.assertIn("Fern Optics", text)
        self.assertNotIn("New client", text)
        self.assertIn("New client", perform.taught("add client", self.skill, self.given))


@needs_browser
class ChangeTests(unittest.TestCase):
    """Editing and deleting, learned in design "a" and done in design "b". Neither is written anywhere."""

    PLACES = {"tables": {"clients": "customers", "invoices": "bills", "invoice_items": "bill_lines"},
              "columns": {"clients.name": "customers.full_name", "clients.email": "customers.contact_email",
                          "invoices.number": "bills.reference", "invoices.total": "bills.total_cents",
                          "invoices.status": "bills.status", "invoices.deleted_at": "bills.deleted_at",
                          "invoice_items.description": "bill_lines.details"},
              "cents": ["invoices.total"], "words": {}, "log": ["audit_log"]}

    @classmethod
    def setUpClass(cls):
        from test_record import RecorderTests

        def edit(page):
            page.get_by_role("link", name="Clients").click()
            page.get_by_role("row").filter(has_text=NAMES[-1]).get_by_role("link", name="Edit").click()
            page.get_by_label("Email").click()
            page.keyboard.press("ControlOrMeta+a")
            page.keyboard.type("training@example.test")
            page.get_by_role("button", name="Save changes").click()
        cls.edit = learn(RecorderTests().record(edit))
        cls.trash = learn(RecorderTests().record(RecorderTests.delete("INV-0600")))

    def go(self, skill, given, model, mail=0, **options):
        from effectport.screen import Screen, browser
        from toy import Server
        with TemporaryDirectory() as folder, Server(folder, design="b", **options) as app, browser(app.origin) as page:
            screen = Screen(page)
            screen.open("/")
            before = read(app.db)
            perform.by_model(screen, model, "do it", given.values())
            page.wait_for_timeout(200)
            after = read(app.db)
        profile, _ = mapping.ask(skill, before, Fake(self.PLACES))
        return verify(skill, given, before, after, profile, mail=mail)

    def test_edit(self):
        given = {"clients.name": NAMES[-2], "clients.email": "fresh@example.test"}
        for options, verdict, where in [({}, "match", ()), ({"mail": None}, "unknown", ()),
                                        ({"wrong_record": True}, "mismatch", ("record.clients.name",)),
                                        ({"pretend": True}, "mismatch", ("clients.updated",))]:
            with self.subTest(options=options):
                result = self.go(self.edit, given, script(
                    [("click", "link", "Customers", {})], [("click", "link", "Change details", {"row": NAMES[-2]})],
                    [("fill", "textbox", "Contact email", {"value": "fresh@example.test"}), ("click", "button", "Update", {})]),
                    **options)
                self.assertEqual((result.verdict, result.report.changed), (verdict, where), result.reasons())

    def test_delete(self):
        given = {"invoices.number": "B-0597"}
        for number, options, verdict in [("B-0597", {}, "match"), ("B-0597", {"hard_delete": True}, "mismatch"),
                                         ("B-0594", {}, "mismatch")]:
            with self.subTest(number=number, options=options):
                result = self.go(self.trash, given, script(
                    [("click", "link", "Bills", {})], [("click", "link", number, {})],
                    [("click", "button", "Move to bin", {})], [("click", "button", "Yes, move it", {})]), **options)
                self.assertEqual(result.verdict, verdict, result.reasons())


if __name__ == "__main__":
    unittest.main()
