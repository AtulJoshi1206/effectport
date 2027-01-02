"""Run Inkvoice service actions from its backend source directory."""
import os
import json
import subprocess
import sys
from pathlib import Path


from effectport import App


def run(db, mode, identity=""):
    output = subprocess.check_output(
        ["bun", "ep.ts", mode, str(identity)], text=True, cwd=sys.argv[2],
        env=dict(PATH=os.environ["PATH"], DATABASE_PATH=str(db)), timeout=60
    ).strip()
    return output.splitlines()[-1] if output else None


def check_ink(folder):
    db = Path(folder) / "test.db"
    client = run(db, "init")
    # Inkvoice's mail settings do not reach our sink. Nothing measures its mail,
    # so there is no counter and mail evidence must stay unknown.
    app = App(db, "ink", count=None)
    saved = app.check("save draft", lambda: run(db, "draft", client))
    print("ink save", saved.verdict, saved)
    [identity] = app.ids()
    original = app.values(identity)
    (Path(folder) / "truth.json").write_text(json.dumps(original))
    print(original)
    deleted = app.check("delete draft", lambda: run(db, "delete", identity))
    print("ink delete", deleted.verdict, deleted)
    for report in (saved, deleted):
        if report.verdict != "unknown" or report.unknown != ("smtp.added",):
            raise AssertionError(report)
    if (original["amount"] != 10000 or original["currency"] != "USD"
            or not original["number"].startswith("DRAFT-")):
        raise AssertionError("Unexpected Inkvoice fields")
    run(db, "restore", identity)
    if app.values(identity) != original:
        raise AssertionError("Restore failed")
