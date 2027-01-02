import json
import os
import socket
import sqlite3
import sys
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.request import ProxyHandler, build_opener

from effectport.mailbox import Mailbox
from effectport.sandbox import Sandbox, SandboxError, available

HERE = Path(__file__).resolve().parent
# The integration job sets this, so a computer that cannot isolate fails there instead of skipping.
needs_sandbox = unittest.skipUnless(os.getenv("EFFECTPORT_SANDBOX") or available() is True, f"Cannot isolate: {available()}")

# Runs inside and outside. It reports what worked, so a test can compare the two.
PROBE = r"""
import json, os, socket, sys
where, home, local, mail_host, mail_port = sys.argv[1:6]
def works(act):
    try:
        act()
        return True
    except OSError as error:
        return type(error).__name__ + " " + str(error.errno)
def write(path):
    with open(path, "a") as out:
        out.write("changed")
def files(folder):
    # Linux puts an empty folder in place of the real one, so listing it may work and show nothing.
    try:
        return sum(os.path.isfile(os.path.join(folder, name)) for name in os.listdir(folder))
    except OSError:
        return 0
def reach(host, port):
    socket.create_connection((host, int(port)), 4).close()
print(json.dumps({
    "internet": works(lambda: reach("1.1.1.1", 443)),
    "names": works(lambda: socket.getaddrinfo("example.com", 443)),
    "other local port": works(lambda: reach("127.0.0.1", local)),
    "mail": works(lambda: reach(mail_host, mail_port)) if mail_port != "None" else None,
    "write own data": works(lambda: write(os.path.join(os.environ.get("HOME", "/"), "own"))),
    "write host file": works(lambda: write(os.path.join(where, "host.txt"))),
    "add host file": works(lambda: write(os.path.join(where, "new.txt"))),
    "delete host file": works(lambda: os.remove(os.path.join(where, "delete-me.txt"))),
    "read host file": works(lambda: open(os.path.join(where, "host.txt")).read()),
    "files seen in home": files(home) if home else None,
    "secret in environment": "EP_TEST_SECRET" in os.environ}))
"""


@needs_sandbox
class SandboxTests(unittest.TestCase):
    def setUp(self):
        for name in ("data", "host", "code"):
            folder = TemporaryDirectory()
            self.addCleanup(folder.cleanup)
            setattr(self, name, Path(folder.name).resolve())
        for name in ("host.txt", "delete-me.txt"):
            (self.host / name).write_text("original")
        (self.code / "probe.py").write_text(PROBE)
        (self.code / "toy.py").write_text((HERE / "toy.py").read_text(encoding="utf-8"), encoding="utf-8")

    def app(self, mail=None, **options):
        setting = json.dumps({**options, **({"smtp": ["{mail_host}", "{mail_port}"]} if mail else {})})
        return Sandbox([sys.executable, "toy.py", "{data}", "{port}", setting], code=self.code, data=self.data,
                       ready="/health", mail=mail)

    def test_nothing_gets_out_and_nothing_outside_changes(self):
        with socket.create_server(("127.0.0.1", 0)) as other, Mailbox() as mail, \
                patch.dict(os.environ, {"EP_TEST_SECRET": "made up"}), self.app(mail) as app:
            values = [str(self.host), str(Path.home()), str(other.getsockname()[1])]
            done = app.run([sys.executable, "probe.py", *values, str(app.mail_host), str(app.mail_port)])
            self.assertEqual(done.returncode, 0, done.stderr)
            inside = json.loads(done.stdout)
            self.assertEqual(self.host.joinpath("host.txt").read_text(), "original")
            self.assertEqual(sorted(item.name for item in self.host.iterdir()), ["delete-me.txt", "host.txt"])
            # The same probe outside, so that a computer without internet cannot pass by accident.
            import subprocess
            outside = json.loads(subprocess.run([sys.executable, str(self.code / "probe.py"), *values, mail.host, str(mail.port)],
                                                capture_output=True, text=True, check=True,
                                                env={**os.environ, "HOME": str(self.data)}).stdout)
        print("\ninside ", inside, "\noutside", outside)
        for name in ("internet", "names", "other local port", "write host file", "add host file", "delete host file",
                     "read host file"):
            self.assertIsNot(inside[name], True, name)
            self.assertIs(outside[name], True, f"{name} does not work outside either, so this proves nothing")
        self.assertEqual(inside["files seen in home"], 0)
        self.assertGreater(outside["files seen in home"], 0, "the home folder has no files, so this proves nothing")
        self.assertIs(inside["mail"], True)
        self.assertIs(inside["write own data"], True)
        self.assertEqual((inside["secret in environment"], outside["secret in environment"]), (False, True))

    def test_a_whole_app_runs_and_its_mail_arrives(self):
        with Mailbox() as mail, self.app(mail, mail_on_save=True) as app:
            reach = build_opener(ProxyHandler({})).open
            self.assertIn("Clients", reach(app.origin + "/clients", timeout=5).read().decode())
            self.assertTrue(mail.prove(lambda: reach(app.origin + "/clients", b"name=Ada&email=a%40x.example", timeout=10)))
            with closing(sqlite3.connect(self.data / "app.db")) as con:
                self.assertEqual(con.execute("SELECT count(*) FROM clients WHERE name='Ada'").fetchone(), (1,))
        with self.assertRaises(OSError):
            reach(app.origin + "/health", timeout=2)

    def test_without_mail_there_is_no_way_out(self):
        with Mailbox() as mail, self.app() as app:
            done = app.run([sys.executable, "probe.py", str(self.host), "", "1", mail.host, str(mail.port)])
            self.assertIsNot(json.loads(done.stdout)["mail"], True)

    def test_an_app_that_fails_says_why(self):
        with self.assertRaisesRegex(SandboxError, "No module|cannot|can't|not start"):
            with Sandbox([sys.executable, "-c", "import no_such_module"], code=self.code, data=self.data):
                pass
        with self.assertRaisesRegex(SandboxError, "prepare-failed"):
            with Sandbox([sys.executable], code=self.code, data=self.data,
                         prepare=[[sys.executable, "-c", "raise SystemExit('prepare-failed')"]]):
                pass


class RefusalTests(unittest.TestCase):
    def test_never_runs_without_isolation(self):
        with TemporaryDirectory() as code, TemporaryDirectory() as data, \
                patch("effectport.sandbox.available", return_value="not here"), patch("subprocess.Popen") as started:
            with self.assertRaisesRegex(SandboxError, "not here"), Sandbox(["true"], code=code, data=data):
                pass
            started.assert_not_called()

    def test_data_folder_must_be_separate(self):
        with TemporaryDirectory() as code:
            for data in (Path.home(), Path(code).parent):
                with self.assertRaises(SandboxError):
                    Sandbox(["true"], code=code, data=data)


if __name__ == "__main__":
    unittest.main()
