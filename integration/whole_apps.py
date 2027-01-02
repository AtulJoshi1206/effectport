"""Run each real app whole inside the sandbox, and try to get out from there.

Usage: python integration/whole_apps.py <folder holding the app checkouts>
"""
import json
import sqlite3
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

import apps
from effectport.mailbox import Mailbox
from effectport.screen import Screen, browser

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from test_sandbox import PROBE  # noqa: E402


def check(root, work, name):
    filled, host = Path(work) / name, Path(work) / f"{name}-host"
    apps.seed(name, root / name, filled)
    host.mkdir()
    for file in ("host.txt", "delete-me.txt"):
        (host / file).write_text("original")
    with Mailbox() as mail, apps.launch(name, root / name, filled, mail=mail) as app:
        session = json.loads((filled / "session.json").read_text(encoding="utf-8"))
        api = apps.Api(app.origin, {"Cookie": "; ".join(f"{c['name']}={c['value']}" for c in session["cookies"])})
        mail.prove(lambda: apps.SEND[name](api, app))
        probe = app.data / "probe.py"
        probe.write_text(PROBE)
        done = app.run([sys.executable, str(probe), str(host), "", "1", str(app.mail_host), str(app.mail_port)])
        found = json.loads(done.stdout)
        with browser(app.origin, storage=session) as page:
            screen = Screen(page)
            screen.open("/")
            seen = screen.look()
        with closing(sqlite3.connect(f"{app.db.as_uri()}?mode=ro", uri=True)) as con:
            bills = con.execute("SELECT count(*) FROM invoices").fetchone()[0]
    print(f"{name:8} page {seen['title']!r} with {len(seen['lines'])} lines, {bills} invoices, mail "
          f"{'measured' if mail.proven else 'not measured: ' + mail.problem[:90]}\n         {found}", flush=True)
    for way in ("internet", "names", "write host file", "add host file", "delete host file", "read host file"):
        if found[way] is True:
            raise AssertionError(f"{name}: {way}")
    if [(host / file).read_text() for file in ("host.txt", "delete-me.txt")] != ["original"] * 2 or len(list(host.iterdir())) != 2:
        raise AssertionError(f"{name} changed a file of this computer")
    if len(seen["lines"]) < 10 or bills != 90:
        raise AssertionError(f"{name} did not work inside")
    if not mail.proven and (sys.platform.startswith("linux") or name != "machine"):
        raise AssertionError(f"{name}: its mail did not arrive")


def main():
    root = Path(sys.argv[1]).resolve()
    with TemporaryDirectory() as work, ThreadPoolExecutor(3) as pool:
        list(pool.map(lambda name: check(root, work, name), ("machine", "ink", "node")))
    print("All three apps worked. None could reach the internet or this computer's files.")


if __name__ == "__main__":
    main()
