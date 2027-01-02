"""Compare transferring a source demonstration with recording directly on target."""
from collections import Counter
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

from effectport import transfer_insert
from effectport.record import Recorder
from effectport.screen import browser, StepError
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tests"))
from toy import REVIEWED_LOGS, Server


def teach(design):
    source = design == "a"
    with TemporaryDirectory() as folder, Server(folder, design=design) as app, browser(app.origin) as page:
        recorder = Recorder(page, app.db, mail=lambda: 0)
        recorder.screen.open("/")
        recorder.start()
        page.get_by_role("link", name="Clients" if source else "Customers").click()
        page.get_by_role("link", name="New client" if source else "Add customer").click()
        page.get_by_label("Name" if source else "Full name").fill("Example Ltd")
        page.get_by_label("Email" if source else "Contact email").fill("hello@example.test")
        page.get_by_role("button", name="Create client" if source else "Add to address book").click()
        return recorder.stop()


cases = [
    ("normal", {}, "match"),
    ("renamed", {"labels":{"create":"Save customer"}}, "match"),
    ("collapsed", {"email_under_more":True}, "match"),
    ("duplicate", {"twice":True}, "mismatch"),
    ("delayed", {"late":0.08}, "mismatch"),
    ("mail off", {}, "unknown"),
    ("unsafe control", {"labels":{"create":"Save and send"}}, "blocked"),
]


def evaluate(design):
    start = perf_counter()
    source = teach(design)
    setup = perf_counter() - start
    keys = ("clients.name","clients.email") if design == "a" else ("customers.full_name","customers.contact_email")
    values = dict(zip(keys, ("Independent Ltd","second@example.test")))
    outcomes = {}
    stats = Counter()
    for name, options, expected in cases:
        def factory(folder):
            app = Server(folder, design="b", **options)
            if name != "mail off":
                app.mail = lambda: 0  # No transport in these fixtures.
            return app
        try:
            result = transfer_insert(source, factory, values, ignore=REVIEWED_LOGS, wait=0.4)
            actual = result.report.verdict
        except StepError:
            actual = "blocked"
        outcomes[name] = actual
        stats["wrong_matches"] += int(actual == "match" and expected != "match")
        stats["unnecessary_blocks"] += int(actual != "match" and expected == "match")
        stats["unknowns"] += int(actual == "unknown")
        stats["correct"] += int(actual == expected)
    return dict(stats, cases=len(cases), setup_seconds=round(setup, 3),
                total_seconds=round(perf_counter()-start, 3), model_calls=0,
                target_demonstrations=int(design == "b"), outcomes=outcomes)


if __name__ == "__main__":
    results = {name:evaluate(design) for name,design in [("transfer","a"), ("target_training","b")]}
    print(json.dumps(results, indent=2))
    if any(row["correct"] != row["cases"] for row in results.values()):
        raise SystemExit("Trial outcomes differ from the reference")
