"""Profile-driven checks for disposable, single-invoice databases."""
import json
import sqlite3
from contextlib import closing
from decimal import Decimal
from pathlib import Path

from .core import Action
from .mail import observe_with_mail
from .observe import normalize, read_fields


class App:
    def __init__(self, db, profile, *, count=None, wait_seconds=0.5):
        self.db = Path(db).resolve(strict=True)
        path = Path(profile)
        if not path.is_file():
            path = Path(__file__).with_name("profiles") / (str(profile) + ".json")
        config = json.loads(path.read_text(encoding="utf-8"))
        self.tables = config["tables"]
        self.fields = config["fields"]
        self.ignore = config["ignore"]
        self.units = config["units"]
        self.key = config["key"]
        self.goals = {k: Action(k, v) for k, v in config["actions"].items()}
        if self.units not in ("major", "cents") or set(self.tables.values()) != {"invoice", "item"}:
            raise ValueError("Invalid units or table mappings")
        if len(self.tables) != 2 or set(self.ignore).intersection(self.tables):
            raise ValueError("Ambiguous or ignored required table")
        self.table = next(k for k, v in self.tables.items() if v == "invoice")
        self.count = count
        self.wait_seconds = wait_seconds

    def ids(self):
        def quote(name):
            return '"' + name.replace('"', '""') + '"'
        with closing(sqlite3.connect(self.db.as_uri() + "?mode=ro", uri=True)) as con:
            return [r[0] for r in con.execute(
                f"SELECT t.{quote(self.key)} FROM {quote(self.table)} AS t")]

    def values(self, identity):
        data = read_fields(self.db, self.table, self.fields, key=self.key, identity=identity)
        if data["amount"] is not None:
            amount = Decimal(str(data["amount"])) * (100 if self.units == "major" else 1)
            if amount != amount.to_integral_value():
                raise ValueError("Fractional cent")
            data["amount"] = int(amount)
        return data

    def observe(self, action):
        raw = observe_with_mail(self.db, action, count=self.count,
                                wait_seconds=self.wait_seconds, ignore=self.ignore)
        return normalize(raw, self.tables)

    def check(self, name, action):
        goal = self.goals[name]
        if name == "delete draft":
            ids = self.ids()
            if len(ids) != 1:
                raise ValueError("Use one disposable draft")
            before = self.values(ids[0])
            if before["status"] != "draft" or before.get("deleted") is not None:
                raise ValueError("Expected an active draft")
        effects = self.observe(action)
        if name == "delete draft":
            retained = self.ids() == ids
            effects["retained"] = retained
            effects["trashed"] = retained and self.values(ids[0]).get("deleted") is not None
        return goal.check(effects)
