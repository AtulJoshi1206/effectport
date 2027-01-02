import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from effectport import mapping, perform
from effectport.changes import read
from effectport.route import Broken, Route, _pattern, follow, generalise, keep, repair
from effectport.skill import learn
from effectport.verify import verify
from test_perform import Fake, script
import test_record
from test_record import needs_browser

PLACES = {"tables": {"clients": "customers", "invoices": "bills", "invoice_items": "bill_lines"},
          "columns": {"clients.name": "customers.full_name", "clients.email": "customers.contact_email",
                      "invoices.number": "bills.reference", "invoices.total": "bills.total_cents",
                      "invoices.status": "bills.status", "invoices.deleted_at": "bills.deleted_at",
                      "invoice_items.description": "bill_lines.details"},
          "cents": ["invoices.total"], "words": {}, "log": ["audit_log"]}
CLIENT = {"clients.name": "Fern Optics", "clients.email": "desk@fern.example"}
OTHER = {"clients.name": "Bay Framing", "clients.email": "hi@bay.example"}


class GeneraliseTests(unittest.TestCase):
    def test_values_become_inputs(self):
        steps = [dict(do="fill", role="textbox", name="Name", value="Fern Optics", **{"in": 'dialog "Add"'}),
                 dict(do="click", role="button", name="Edit", **{"in": 'row "Fern Optics desk@fern.example - 2"'}),
                 dict(do="fill", role="textbox", name="Email", value="x", **{"in": 'row "A B" in dialog "Edit Fern Optics"'}),
                 dict(do="click", role="link", name="DRAFT-745a8d", **{"in": 'row "DRAFT-745a8d Bay Framing $542.00 Draft"'})]
        made = generalise(steps, {"n": "Fern Optics", "total": "542"})
        self.assertEqual(made[0]["value"], "{n}")
        self.assertEqual(made[1], dict(do="click", role="button", name="Edit", shows=["n"]))
        self.assertEqual((made[2]["in"], made[2]["value"]), ('dialog "Edit {n}"', "x"))
        self.assertEqual(made[3]["shows"], ["total"])

    def test_numbered_names(self):
        self.assertEqual(_pattern("DRAFT-745a8d"), _pattern("DRAFT-99c1"))
        self.assertEqual(_pattern("#20270101-88"), "#0")
        self.assertNotEqual(_pattern("INV-12"), _pattern("DRAFT-12"))
        self.assertIsNone(_pattern("Edit"))


@needs_browser
class RouteTests(unittest.TestCase):
    """A way found by a model is saved, used again without one, and repaired when the app changes."""

    @classmethod
    def setUpClass(cls):
        cls.add = learn(test_record.RecorderTests().record(test_record.RecorderTests.add("Northgate Pottery", "hello@northgate.example")))
        cls.trash = learn(test_record.RecorderTests().record(test_record.RecorderTests.delete("INV-0600")))

    def app(self, skill, given, act, **options):
        """One fresh app, one try, one verdict."""
        from effectport.screen import Screen, browser
        from toy import Server
        with TemporaryDirectory() as folder, Server(folder, design="b", **options) as app, browser(app.origin) as page:
            screen = Screen(page)
            screen.open("/")
            before = read(app.db)
            self.did = act(screen)
            page.wait_for_timeout(200)
            after = read(app.db)
        self.profile, _ = mapping.ask(skill, before, Fake(PLACES))
        return verify(skill, given, before, after, self.profile, mail=0)

    def route(self, skill, given, model):
        result = self.app(skill, given, lambda screen: perform.by_model(screen, model, "x", given.values()))
        return keep(self.did, given, self.profile, skill, result)

    def adding(self):
        return self.route(self.add, CLIENT, script(
            [("click", "link", "Customers", {})], [("click", "link", "Add customer", {})],
            [("fill", "textbox", "Full name", {"value": CLIENT["clients.name"]}),
             ("fill", "textbox", "Contact email", {"value": CLIENT["clients.email"]}),
             ("click", "button", "Add to address book", {})]))

    def deleting(self):
        return self.route(self.trash, {"invoices.number": "B-0597"}, script(
            [("click", "link", "Bills", {})], [("click", "link", "B-0597", {})],
            [("click", "button", "Move to bin", {})], [("click", "button", "Yes, move it", {})]))

    def test_used_again_with_other_values_and_no_model(self):
        route = self.adding()
        self.assertNotIn("Fern", str(route.steps))
        with TemporaryDirectory() as folder:
            path = Path(folder) / "route.json"
            route.save(path)
            route = Route.load(path)
        self.assertEqual(self.app(self.add, OTHER, lambda s: follow(s, route, OTHER)).verdict, "match")
        other = self.deleting()
        given = {"invoices.number": "B-0594"}
        self.assertEqual(self.app(self.trash, given, lambda s: follow(s, other, given)).verdict, "match")

    def test_only_a_match_is_kept(self):
        with self.assertRaises(ValueError):
            self.route(self.add, CLIENT, Fake({"done": True}))

    def fix(self, skill, route, given, model, limit=3, **options):
        def attempt(act):
            return self.app(skill, given, act, **options)
        return repair("the task", skill, route, given, model, attempt, limit=limit)

    def test_renamed_button(self):
        route, options = self.adding(), {"labels": {"create": "Store customer"}}
        with self.assertRaises(Broken) as broken:
            self.app(self.add, OTHER, lambda s: follow(s, route, OTHER), **options)
        self.assertEqual(broken.exception.place, 4)
        fixed, tries = self.fix(self.add, route, OTHER, script([("click", "button", "Store customer", {})]), **options)
        self.assertEqual([item["verdict"] for item in tries], ["match"])
        self.assertEqual(fixed.steps[-1]["name"], "Store customer")
        self.assertEqual((fixed.skill, fixed.profile), (route.skill, route.profile))
        self.assertIn("step 5", fixed.repairs[0]["problem"])
        # The repaired way then works by itself, with other values.
        self.assertEqual(self.app(self.add, CLIENT, lambda s: follow(s, fixed, CLIENT), **options).verdict, "match")

    def test_moved_field(self):
        route, options = self.adding(), {"email_under_more": True}
        fixed, tries = self.fix(self.add, route, OTHER, script(
            [("click", "button", "More details", {})],
            [("fill", "textbox", "Contact email", {"value": OTHER["clients.email"]}),
             ("click", "button", "Add to address book", {})]), **options)
        self.assertEqual([item["verdict"] for item in tries], ["match"])
        self.assertEqual(self.app(self.add, CLIENT, lambda s: follow(s, fixed, CLIENT), **options).verdict, "match")

    def test_wrong_repair_is_tried_again_from_the_start(self):
        """The first try skips the email. The second, in a fresh app, does not."""
        route, options = self.adding(), {"email_under_more": True}
        good = script([("click", "button", "More details", {})],
                      [("fill", "textbox", "Contact email", {"value": OTHER["clients.email"]}),
                       ("click", "button", "Add to address book", {})])
        bad = script([("click", "button", "Add to address book", {})])
        fixed, tries = self.fix(self.add, route, OTHER, Fake(*bad.answers, *good.answers), **options)
        self.assertEqual([item["verdict"] for item in tries], ["mismatch", "match"])
        self.assertEqual(fixed.repairs[-1]["tries"], 2)

    def test_it_gives_up_rather_than_lower_the_bar(self):
        """The app now deletes for good. No way of pressing its buttons can make that a match."""
        route, options = self.deleting(), {"hard_delete": True, "labels": {"sure": "Delete forever"}}
        given, expected = {"invoices.number": "B-0594"}, self.trash.fingerprint()
        one = [lambda prompt: script([("click", "button", "Delete forever", {})]).answers[0](prompt), {"done": True}]
        fixed, tries = self.fix(self.trash, route, given, Fake(*one * 3), **options)
        self.assertIsNone(fixed)
        self.assertEqual([item["verdict"] for item in tries], ["mismatch"] * 3)
        self.assertIn("invoices.updated", str(tries[0]["reasons"]))
        self.assertEqual(self.trash.fingerprint(), expected)

    def test_changed_expectation_is_refused(self):
        route = self.adding()
        route.skill = "something else"
        with self.assertRaises(ValueError):
            self.fix(self.add, route, OTHER, Fake())


if __name__ == "__main__":
    unittest.main()
