import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from effectport import replay


class Reached(Exception):
    """The fixture was accepted and the browser would open next."""


class FixtureTests(unittest.TestCase):
    """macOS keeps its temporary folder behind a link. This builds the same thing anywhere."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.real = Path(folder.name).resolve() / "real"
        self.real.mkdir()
        link = self.real.with_name("link")
        link.symlink_to(self.real, target_is_directory=True)
        kept = tempfile.tempdir
        tempfile.tempdir = str(link)
        self.addCleanup(setattr, tempfile, "tempdir", kept)

    def open(self, place):
        @contextmanager
        def factory(root):
            db = Path(place(root)) / "app.db"
            db.touch()
            yield SimpleNamespace(origin="http://127.0.0.1:8000", db=db)
        with patch.object(replay, "browser", side_effect=Reached), replay._fixture(factory):
            pass

    def test_database_in_a_linked_temporary_folder_is_accepted(self):
        for place in (lambda root: root, lambda root: Path(root).resolve()):
            with self.assertRaises(Reached):
                self.open(place)

    def test_database_elsewhere_is_still_refused(self):
        with self.assertRaises(ValueError):
            self.open(lambda root: self.real)


if __name__ == "__main__":
    unittest.main()
