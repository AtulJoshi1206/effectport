"""Try the learned skills once in an app this code was never developed with.

    python integration/blind.py <recipe.json> <folder with the app, ready to start> <new results file>

The recipe says only how to start the app and where its database is, as in `recipes/`. It may
give `fill`, a command of the app's own that loads sample data. Everything else is found at run
time: Claude sets the app up and signs in, matches the fields, and does each task. The records
to work on are picked from the app's own data. Each task runs once, on what the one before left,
so an app without sample data still has a client and a draft to work on.

Freeze the code with a tag first, and do not run this twice on one app.
"""
import json
import shutil
import sys
import traceback
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from effectport import mapping, perform
from effectport.changes import linked, read
from effectport.claude import Claude
from effectport.mailbox import Mailbox
from effectport.sandbox import Sandbox
from effectport.screen import Screen, browser
from effectport.skill import Skill, number
from effectport.verify import verify

KEPT = Path(__file__).with_name("kept")
OWNER = {"name": "Rosa Lind", "username": "owner", "email": "owner@lind-studio.example", "password": "Synthetic-pass-1",
         "business": "Lind Studio"}
SETUP = ("Get into this app so that its main screens can be used. If it asks for a first account or first-time setup, "
         "create it with the details below. If it asks to sign in, sign in with them. Skip anything optional. Do not add "
         "clients, invoices or other records. You are done when the main menu or dashboard is on screen.\n"
         + "\n".join(f"- {key}: {value}" for key, value in OWNER.items()))
TEST_MAIL = ("Find where this app can send a test email, usually in its settings, and send one to check@example.test. "
             "Change no other setting. Say stuck if the app has no such button.")
NEW = {"clients.business_name": "Fern Optics", "clients.email": "desk@fern.example",
       "invoice_items.description": "Paint van", "invoice_items.quantity": "4", "invoice_items.unit_price": "210.50"}
ORDER = ("add client", "change email", "create draft", "delete draft")


def launch(recipe, code, data, mail):
    return Sandbox(recipe["command"], code=code, data=data, env=recipe.get("env"), prepare=recipe.get("prepare", []),
                   ready=recipe.get("ready", "/"), mail=mail, list_parents=recipe.get("list_parents", False))


def pick(skill, title, profile, state):
    """Values for a task, taken from records the app already holds. None if it holds none that fit."""
    given = {name: NEW[name] for name, about in skill.inputs.items() if about["use"] == "set" and name in NEW}
    if title == "change email":
        given["clients.email"] = "accounts-new@example.test"  # Not the one a client may already have.
    finds = [name for name, about in skill.inputs.items() if about["use"] == "find"]
    if not finds:
        return given
    chosen = next(effect for effect in skill.effects if effect.get("where")) if any(
        effect.get("where") for effect in skill.effects) else None
    table = profile.tables.get(chosen["table"] if chosen else finds[0].split(".", 1)[0])
    options = []
    for key, row in state.get(table, {}).items():
        values = {}
        for name in finds:
            place = profile.columns.get(name)
            if not place:
                continue
            other, column = place.split(".", 1)
            held = {record.get(column) for _, record in linked(state, table, key, row, other)} - {None, ""}
            if len(held) == 1:
                value = held.pop()
                found = number(value)
                values[name] = str(value) if found is None else format(found / (100 if name in profile.cents else 1), "f")
        states = [(name, rule["is"]) for name, rule in (chosen or {}).get("where", {}).items() if "is" in rule]
        fits = all(row.get((profile.columns.get(name) or ".").split(".", 1)[1]) == profile.words.get(name, {}).get(word, word)
                   for name, word in states if profile.columns.get(name))
        gone = profile.columns.get("invoices.deleted_at")
        if values and fits and not (gone and gone.startswith(f"{table}.") and row.get(gone.split(".", 1)[1])):
            options.append(values)
    # A record the values single out, from the middle, so that it is not simply the newest one.
    single = [values for values in options if options.count(values) == 1]
    return {**single[len(single) // 2], **given} if single else None


def main(model=None):
    recipe = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    code, out, model = Path(sys.argv[2]).resolve(), Path(sys.argv[3]), model or Claude()
    if out.exists():
        raise SystemExit(f"{out} already exists. An app counts as unseen only once.")
    rows, notes = [], {"app": recipe.get("name", "?"), "model": getattr(model, "model", "?")}

    def save():
        out.write_text(json.dumps(dict(notes, tasks=rows), indent=1, default=str) + "\n", encoding="utf-8")
    save()
    with TemporaryDirectory() as folder:
        filled = Path(folder) / "filled"
        filled.mkdir()
        start = perf_counter()
        with Mailbox() as mail, launch(recipe, code, filled, mail) as app, browser(app.origin) as page:
            screen = Screen(page)
            screen.open(recipe.get("start", "/"))
            run = perform.by_model(screen, model, SETUP, OWNER.values(), turns=30)
            notes.update(setup=run.said, setup_why=run.why, setup_steps=len(run.steps), setup_cost=round(run.cost, 4),
                         setup_seconds=round(perf_counter() - start))
            session, home = page.context.storage_state(), page.url.replace(app.origin, "")
            if recipe.get("fill"):
                done = app.run(recipe["fill"], timeout=300)
                notes["fill"] = "done" if done.returncode == 0 else (done.stderr or done.stdout)[-300:]
            tried = []
            mail.prove(lambda: tried.append(perform.by_model(screen, model, TEST_MAIL, ["check@example.test"], turns=12)))
            notes.update(mail="measured" if mail.proven else f"not measured: {mail.problem or tried[0].why}")
            page.wait_for_timeout(1500)
        print(f"setup: {run.said} ({run.why}) in {notes['setup_seconds']} s, sample data: {notes.get('fill', 'none')}, "
              f"mail {notes['mail']}", flush=True)
        save()
        latest = filled
        for turn, title in enumerate(ORDER):
            skill, row = Skill.load(KEPT / f"{title}.skill.json"), {"task": title}
            rows.append(row)
            try:
                data = Path(folder) / f"run-{turn}"
                shutil.copytree(latest, data)
                latest = data
                with Mailbox() as mail, launch(recipe, code, data, mail) as app, browser(app.origin, storage=session) as page:
                    # Proven during setup, with the same settings.
                    mail.proven = notes["mail"] == "measured"
                    screen = Screen(page)
                    screen.open(home)
                    state = read(data / recipe["database"])
                    profile, replies = mapping.ask(skill, state, model)
                    row.update(records=sum(map(len, state.values())), profile=asdict(profile),
                               mapping_cost=round(sum(r.cost for r in replies), 4))
                    inputs = pick(skill, title, profile, state)
                    if inputs is None:
                        row["result"] = "not tried: the app holds no record that fits"
                        continue
                    row["inputs"], before = inputs, read(data / recipe["database"])
                    run = perform.by_model(screen, model, perform.taught(title, skill, inputs), inputs.values())
                    page.wait_for_timeout(1500)
                    result = verify(skill, inputs, before, read(data / recipe["database"]), profile, mail=mail())
                    row.update(result=result.verdict, reasons=result.reasons(), claimed=run.said, why=run.why,
                               steps=[f"{s['do']} {s['role']} {s['name'][:60]!r} {s.get('value', '')}".strip() for s in run.steps],
                               failed=run.failed, invented=run.invented, seconds=round(run.seconds), calls=run.calls,
                               cost=round(run.cost, 4), changed=[f"{c.op} {c.table}" for c in _changes(before, data, recipe)])
            except Exception as error:  # A crash is a result too, and the next task still gets its turn.
                row.update(result="crashed", error=f"{type(error).__name__}: {error}"[:600], where=traceback.format_exc()[-600:])
            finally:
                print(f"{title:13} {row.get('result')}. Claude said {row.get('claimed', 'nothing')}. "
                      f"{'; '.join(row.get('reasons', []))[:300]}{row.get('error', '')[:300]}", flush=True)
                save()


def _changes(before, data, recipe):
    from effectport.changes import diff
    return diff(before, read(data / recipe["database"]))


if __name__ == "__main__":
    main()
