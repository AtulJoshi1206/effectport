"""Cross-schema changes. Source and target use different table and control names."""
from tempfile import TemporaryDirectory
import unittest

from effectport.record import Recorder
from effectport.screen import StepError, browser
from test_record import needs_browser
import test_record
from toy import NAMES, REVIEWED_LOGS, Server


def record(act):
    with TemporaryDirectory() as folder, Server(folder) as app, browser(app.origin) as page:
        recorder = Recorder(page, app.db, mail=lambda: 0)
        recorder.screen.open("/")
        recorder.start()
        act(page)
        return recorder.stop(0)


def edit(page):
    page.get_by_role("link", name="Clients").click()
    page.get_by_role("row").filter(has_text=NAMES[-1]).get_by_role("link", name="Edit").click()
    page.get_by_label("Email").fill("training@example.test")
    page.get_by_role("button", name="Save changes").click()


@needs_browser
class ChangeTransfer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.email = record(edit)
        cls.trash = record(test_record.RecorderTests.delete("INV-0600"))

    def trial(self, source, identity, value=None, *, mail=True, **options):
        from effectport import transfer_change
        def factory(folder):
            app = Server(folder, design="b", **options)
            if mail:
                app.mail = lambda: 0
            return app
        return transfer_change(source, factory, identity=identity, value=value,
                               ignore=REVIEWED_LOGS, wait=0.2)

    def test_only_target_email(self):
        def check(**options):
            return self.trial(self.email, NAMES[-2], "fresh@example.test", **options).verdict
        self.assertEqual(check(), "match")
        self.assertEqual(check(wrong_record=True), "mismatch")
        self.assertEqual(check(pretend=True), "mismatch")
        self.assertEqual(check(mail=False), "unknown")

    def test_retained_draft(self):
        self.assertEqual(self.trial(self.trash, "B-0597").verdict, "match")
        self.assertEqual(self.trial(self.trash, "B-0597", hard_delete=True).verdict, "mismatch")
        with self.assertRaises(StepError):
            self.trial(self.trash, "B-0598")
