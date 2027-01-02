"""Optional MiniLM trial from a measured Invoice Machine trace to Inkvoice."""
import json
import os

from effectport import snapshot
from effectport.encoder import minilm
from effectport.skills import learn
from effectport.transfer import adapt, MissingMail
from ink import run


def record(app, identity):
    return dict(app.values(identity), id=identity,
                items=snapshot(app.db)["invoice_items"].total())


def transfer(folder, before, after, mail_delta):
    # This is a reviewed intent label, not a claim of a recorded GUI session.
    workflow = {"steps": [{"intent": "Trash draft", "action": "click"}]}
    skill = learn(workflow, before, after, mail_count=mail_delta)
    db = folder / "test.db"
    reference = json.loads((folder / "truth.json").read_text())
    output = folder / "generated.json"
    try:
        adapt(
            skill, db, minilm(os.environ["EFFECTPORT_MODEL"]), reference=reference,
            trial=lambda copy, key: run(copy, "delete", key),
            restore=lambda copy, key: run(copy, "restore", key),
            count=None, output=output,
            ignored=["activity_log", "search_index", "search_index_content", "search_index_data",
                     "search_index_docsize", "search_index_idx"],
        )
    except MissingMail as error:
        if output.exists():
            raise AssertionError("Unverified profile persisted")
        print("Machine -> Inkvoice: database restored.", error, flush=True)
    else:
        raise AssertionError("Expected missing mail evidence")
