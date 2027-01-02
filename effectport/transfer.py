"""Bounded profile search. Never execute code supplied by a model."""
from contextlib import closing
from itertools import product
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from .app import App
from .core import Action
from .observe import snapshot


class MissingMail(ValueError):
    """The database matched but the mail channel was unobserved."""


def describe(db):
    """Only schema names and primary keys are exposed to the ranker."""
    with closing(sqlite3.connect(Path(db).resolve(strict=True).as_uri()+"?mode=ro", uri=True)) as con:
        return {name: dict(con.execute("SELECT name,pk FROM pragma_table_info(?)", (name,)))
                for (name,) in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def propose(skill, schema, rank):
    """Generate ranked hypotheses for a single-key header and item table."""
    header = rank("invoices", [n for n, cols in schema.items() if len(cols) >= 6])[0]
    item = rank("invoice items", [n for n in schema if n != header])[0]
    columns = schema[header]
    [key] = [name for name, pk in columns.items() if pk]
    names = [name for name in columns if name != key]
    prompts = dict(status="invoice status", number="invoice number", currency="currency",
                   amount="total amount", deleted="deleted at")
    options = []
    for field, prompt in prompts.items():
        ranked = rank(prompt, names)
        exact = [prompt.replace(" ", "_"), field, "total" if field == "amount" else field]
        options.append(sorted(ranked, key=lambda n: exact.index(n) if n in exact else 3)[:3])
    combinations = sorted(product(*options), key=lambda row: sum(
        choices.index(col) for col, choices in zip(row, options)))
    for row in combinations:
        if len(set(row)) != len(row):
            continue
        for unit in ("major", "cents"):
            yield dict(key=key, tables={header:"invoice", item:"item"},
                       fields=dict(zip(prompts, row)), units=unit, ignore=[],
                       actions={skill.goal.name:dict(skill.goal.expected)})


def adapt(skill, db, rank, *, reference, trial, restore, count, output, limit=12, ignored=()):
    """Use trusted test callbacks with private copies. Never run against the original."""
    if (set(reference) != {"status","number","currency","amount","deleted"}
            or reference["status"] != "draft" or reference["deleted"] is not None
            or not reference["amount"] or not reference["currency"]):
        raise ValueError("Need independent draft values")
    schema = describe(db)
    with TemporaryDirectory() as work:
        path = Path(work) / "proposal.json"
        for attempt, candidate in enumerate(propose(skill, schema, rank), 1):
            if attempt > limit:
                break
            candidate["ignore"] = list(ignored)
            path.write_text(json.dumps(candidate, indent=2))
            copy = Path(work) / f"{attempt}.db"
            uri = Path(db).resolve(strict=True).as_uri() + "?mode=ro"
            with closing(sqlite3.connect(uri, uri=True)) as src, closing(sqlite3.connect(copy)) as dst:
                src.backup(dst)
            app = App(copy, path, count=count)
            [identity] = app.ids()
            try:
                if app.values(identity) != reference:
                    continue
            except (ValueError, ArithmeticError):
                continue
            item_table = next(k for k,v in candidate["tables"].items() if v == "item")
            items = snapshot(copy)[item_table]
            if not items:
                raise ValueError("No items to verify")
            report = app.check(skill.goal.name, lambda: trial(copy, identity))
            if report.verdict == "mismatch" or set(report.unknown) - {"smtp.added"}:
                raise ValueError(f"Incompatible or unobserved effects: {report}")
            if any(app.values(identity)[k] != v for k,v in reference.items() if k != "deleted"):
                raise ValueError("Retained draft changed")
            baseline = count() if count else None
            restored = app.observe(lambda: restore(copy, identity))
            restore_goal = Action("restore", {"invoice.added": 1, "invoice.removed": 1, "smtp.added": 0})
            checked = restore_goal.check(restored)
            if (snapshot(copy)[item_table] != items or app.ids() != [identity]
                    or app.values(identity) != reference or checked.verdict == "mismatch"
                    or set(checked.unknown) - {"smtp.added"}):
                raise ValueError("Restore verification failed")
            if report.unknown or checked.unknown or count is None or count() != baseline:
                raise MissingMail("SMTP unknown. No profile saved.")
            with Path(output).open("x", encoding="utf8") as out:
                out.write(path.read_text())
            return attempt
    raise ValueError("No verified mapping within budget")
