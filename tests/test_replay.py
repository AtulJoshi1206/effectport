import unittest
from tempfile import TemporaryDirectory
from effectport import replay_insert, verify_insert
from effectport.record import Recorder, Recording
from effectport.screen import browser, StepError
from test_record import needs_browser
import test_record
from toy import Server


class Verification(unittest.TestCase):
    def test_bad_evidence(self):
        row = dict(table="customers", op="add", after={"name": "Jo"})
        def report(changes, mail=0):
            return verify_insert(Recording([], changes, mail=mail), "customers", {"name": "Jo"})
        self.assertEqual(report([row]).verdict, "match")
        self.assertEqual(report([row], None).verdict, "unknown")
        self.assertEqual(report([row], 1).changed, ("mail",))
        self.assertEqual(report([row, row]).verdict, "mismatch")
        self.assertEqual(report([row, dict(table="other", op="remove")]).unexpected, ("other.remove",))
        self.assertEqual(report([dict(row, after={"name":"Sam"})]).changed, ("field.name",))


@needs_browser
class Transfer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with TemporaryDirectory() as folder, Server(folder) as app, browser(app.origin) as page:
            recorder = Recorder(page, app.db, mail=lambda: 0)
            recorder.screen.open("/")
            recorder.start()
            test_record.RecorderTests.add("First Ltd", "first@example.test")(page)
            cls.source = recorder.stop(0)

    def trial(self, *, measured=True, route=(), **options):
        def factory(folder):
            app = Server(folder, design="b", **options)
            if measured:
                app.mail = lambda: 0  # Fixture has no mail transport.
            return app
        return replay_insert(self.source, factory,
            {"clients.name": "Second Ltd", "clients.email": "second@example.test"},
            table="customers", columns={"clients.name":"full_name", "clients.email":"contact_email"},
            aliases={"Create client":["Save customer"]} if route else {"Clients":["Customers"], "New client":["Add customer"],
                     "Name":["Full name"], "Email":["Contact email"],
                     "Create client":["Add to address book"]},
            ignore=("audit_log",), route=route, wait=0.15)

    def test_transfer_and_repair(self):
        first = self.trial()
        self.assertEqual(first.report.verdict, "match", first)
        again = self.trial(route=first.route, labels={"create":"Save customer"})
        self.assertEqual(again.route[-1], "Save customer")
        self.assertNotIn("Second Ltd", str(again))

    def test_unverified_routes_are_discarded(self):
        for options, expected in [({"twice": True}, "mismatch"), ({"measured": False}, "unknown")]:
            trial = self.trial(**options)
            self.assertEqual(trial.report.verdict, expected)
            self.assertFalse(trial.route)

    def test_unknown_label(self):
        with self.assertRaises(StepError):
            self.trial(labels={"create":"Publish"})

    def test_automatic_repair_and_cache(self):
        from effectport import transfer_insert, mapping_cache, save_route, load_route
        def run(route=(), **options):
            def factory(folder):
                app = Server(folder, design="b", **options)
                app.mail = lambda: 0
                return app
            return transfer_insert(self.source, factory, {
                "clients.name":"Second Ltd", "clients.email":"second@example.test"},
                ignore=("audit_log",), route=route, wait=0.1)
        first = run()
        self.assertEqual(first.report.verdict, "match")
        old = mapping_cache()
        with TemporaryDirectory() as directory:
            from pathlib import Path
            path = Path(directory) / "route.json"
            save_route(first, path)
            self.assertNotIn("Second Ltd", path.read_text())
            repaired = run(load_route(path), labels={"create":"Save customer"}, email_under_more=True)
        self.assertEqual(repaired.route[-1], "Save customer")
        self.assertGreater(mapping_cache().hits, old.hits)
        duplicate = run(repaired.route, twice=True)
        self.assertEqual(duplicate.report.verdict, "mismatch")
        self.assertFalse(duplicate.route)
        with self.assertRaises(ValueError):
            save_route(duplicate, "rejected.json")
        delayed = run(first.route, late=0.05)
        self.assertIn("outbox.add", delayed.report.unexpected)
        self.assertFalse(delayed.route)
        with self.assertRaises(StepError):
            run(first.route, labels={"create":"Save and send customer"})


class MappingTests(unittest.TestCase):
    def test_ambiguity_and_drift(self):
        from effectport.automatic import _mapping, _choose
        with self.assertRaises(StepError):
            _choose("Name", ["Full name", "First name"])
        with self.assertRaises(StepError):
            _choose("Name", ["Name", "Name"])
        with self.assertRaises(StepError):
            _mapping((("customers", ("full_name",)),), ("clients.name", "clients.email"))
