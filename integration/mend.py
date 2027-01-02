"""Change the screens of real apps, as an update would, and let Claude repair the saved routes.

    python integration/mend.py <folder holding the app checkouts> <new results file>

The change is made to the app's own page code on its way to the browser. Each try gets a
fresh app in its sandbox. One case changes what the app does, so that no honest repair exists.
"""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

import apps
from effectport.changes import read
from effectport.claude import Claude
from effectport.mailbox import Mailbox
from effectport.route import Broken, Route, follow, profile_of, repair
from effectport.screen import Screen
from effectport.skill import Skill
from effectport.verify import verify
from faults import GIVEN, KEPT, sql

OTHER = {"clients.business_name": "Loch Cabinets", "clients.email": "ask@loch.example"}
# A renamed button, and a field moved out of sight until a new button is pressed.
RENAME = """(() => { const change = () => document.querySelectorAll('button').forEach((b) => {
  if (b.textContent.trim() === %s && b.closest(%s)) { b.dataset.was = b.textContent; b.textContent = %s; } });
  new MutationObserver(change).observe(document, {childList: true, subtree: true}); change(); })()"""
MOVE = """(() => { const change = () => document.querySelectorAll('input').forEach((input) => {
  if (input.dataset.moved || !input.labels || ![...input.labels].some((l) => l.textContent.trim().startsWith('Email'))) return;
  const part = input.parentElement.closest('div'), form = input.closest('form,[role=dialog]') || document.body;
  if (!part || !form) return;
  input.dataset.moved = '1';
  const box = document.createElement('details'); box.innerHTML = '<summary>Contact details</summary>';
  form.append(box); let whole = part; while (whole.parentElement && !whole.contains(input.labels[0])) whole = whole.parentElement;
  box.append(whole); });
  new MutationObserver(change).observe(document, {childList: true, subtree: true}); change(); })()"""


def cases():
    yield "ink", "add client", "button renamed", RENAME % ("'Save'", "'main,form,body'", "'Store record'"), None, True
    yield "node", "add client", "button renamed", RENAME % ("'Add client'", "'[role=dialog]'", "'Store record'"), None, True
    yield "node", "add client", "email field moved", MOVE, None, True
    yield "ink", "delete draft", "now deletes for good", RENAME % ("'Delete'", "'[role=dialog]'", "'Remove it'"), \
        "CREATE TRIGGER gone AFTER UPDATE OF deleted_at ON invoices WHEN NEW.deleted_at IS NOT NULL BEGIN " \
        "DELETE FROM invoice_items WHERE invoice_id=NEW.id; DELETE FROM invoices WHERE id=NEW.id; END", False


class Bench:
    def __init__(self, root, work, app, title, number, script, change):
        self.root, self.work, self.app, self.title, self.script, self.change = root, work, app, title, script, change
        self.skill = Skill.load(KEPT / f"{title}.skill.json")
        self.route = Route.load(KEPT / f"{app} {title}.route.json")
        self.number, self.count = number, 0

    def attempt(self, act, given):
        self.count += 1
        with Mailbox() as mail, apps.signed_in(self.app, self.root / self.app, self.work / self.app,
                                               self.work / f"mend-{self.number}-{self.count}", mail=mail) as (page, db):
            if self.change:
                sql(db, self.change)
            page.add_init_script(self.script)
            screen = Screen(page)
            screen.open("/")
            before, sent = read(db), mail()
            act(screen)
            page.wait_for_timeout(1000)
            after = read(db)
            count = mail() - sent if mail.proven else None
        return verify(self.skill, given, before, after, profile_of(self.route), mail=count)


def one(root, work, model, number, case):
    app, title, name, script, change, possible = case
    bench, given = Bench(root, work, app, title, number, script, change), GIVEN[title]
    row = dict(app=app, task=title, change=name, can_be_repaired=possible)
    try:
        bench.attempt(lambda screen: follow(screen, bench.route, given), given)
        row["broke"] = "no"
    except Broken as error:
        row["broke"] = str(error)
    before = bench.skill.fingerprint()
    fixed, tries = repair(title, bench.skill, bench.route, given, model, lambda act: bench.attempt(act, given), limit=3)
    row.update(repaired=fixed is not None, tries=tries, same_expectation=bench.skill.fingerprint() == before,
               cost=round(sum(item["cost"] for item in tries), 4))
    if fixed and title == "add client":
        # The repaired route must then work alone, without a model, with other values.
        row["works_again"] = bench.attempt(lambda screen: follow(screen, fixed, OTHER), OTHER).verdict
    row["right"] = row["broke"] != "no" and row["same_expectation"] and row["repaired"] == possible \
        and row.get("works_again", "match") == "match"
    return row


def main(model=None):
    root, out = Path(sys.argv[1]).resolve(), Path(sys.argv[2])
    with TemporaryDirectory() as folder:
        work = Path(folder)
        for app in ("ink", "node"):
            apps.seed(app, root / app, work / app)
        with ThreadPoolExecutor(2) as pool:
            rows = list(pool.map(lambda item: one(root, work, model or Claude(), *item), enumerate(cases())))
    for row in rows:
        verdicts = ", ".join(item["verdict"] for item in row["tries"])
        print(f"{'ok ' if row['right'] else 'BAD'} {row['app']:5} {row['task']:13} {row['change']:21} broke: {row['broke'][:70]}\n"
              f"      tries: {verdicts}. {'Repaired' if row['repaired'] else 'Not repaired'}"
              f"{', and works alone: ' + row['works_again'] if 'works_again' in row else ''}. "
              f"Expected result unchanged: {row['same_expectation']}. ${row['cost']}")
        if not row["repaired"]:
            print(f"      why: {row['tries'][-1]['reasons'][:3]}")
    out.write_text(json.dumps(rows, indent=1) + "\n", encoding="utf-8")
    if not all(row["right"] for row in rows):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
