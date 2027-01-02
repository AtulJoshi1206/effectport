"""Profile-driven checks for disposable, single-invoice databases."""
from ._json import loads
from ._sqlite import reader
from contextlib import closing
from decimal import Decimal
from pathlib import Path

from .core import Action
from .plugins import CounterPlugin, observe_counters
from .observe import normalize, read_fields


class App:
    def __init__(self, db, profile, *, count=None, wait_seconds=0.5, plugins=()):
        self.db = Path(db).resolve(strict=True)
        # A bare name always means a bundled profile, so a file that happens to
        # share the name in the working folder cannot replace it.
        bundled = isinstance(profile, str) and Path(profile).name == profile and not Path(profile).suffix
        path = Path(__file__).with_name("profiles") / f"{profile}.json" if bundled else Path(profile)
        if not path.is_file():
            raise FileNotFoundError(f"No profile {str(profile)!r}")
        config = loads(path.read_text(encoding="utf-8"))
        if not isinstance(config, dict) or set(config) != {
                "key", "tables", "fields", "units", "actions", "ignore"}:
            raise ValueError("Invalid profile keys")
        def name(value):
            return isinstance(value, str) and value.strip() and "\0" not in value
        for part in ("fields", "tables"):
            mapping = config[part]
            if (not isinstance(mapping, dict) or not mapping
                    or not all(name(k) and name(v) for k, v in mapping.items())
                    or len(set(mapping.values())) != len(mapping)):
                raise ValueError("Invalid or duplicate profile mapping")
        if (not isinstance(config["ignore"], list) or not all(map(name, config["ignore"]))
                or not name(config["key"]) or not isinstance(config["actions"], dict)
                or not config["actions"] or not all(isinstance(a, dict) for a in config["actions"].values())):
            raise ValueError("Invalid profile configuration")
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
        if "save draft" in self.goals and "status" not in self.goals["save draft"].expected:
            raise ValueError("State the expected status for save draft")
        self.table = next(k for k, v in self.tables.items() if v == "invoice")
        self.count = count
        self.plugins = tuple(plugins)
        self.wait_seconds = wait_seconds

    def ids(self):
        def quote(name):
            return '"' + name.replace('"', '""') + '"'
        with closing(reader(self.db.as_uri() + "?mode=ro")) as con:
            return [r[0] for r in con.execute(
                f"SELECT t.{quote(self.key)} FROM {quote(self.table)} AS t")]

    def _row(self, identity):
        return read_fields(self.db, self.table, self.fields, key=self.key, identity=identity)

    def values(self, identity):
        data = self._row(identity)
        if data["amount"] is not None:
            amount = Decimal(str(data["amount"])) * (100 if self.units == "major" else 1)
            if not amount.is_finite() or amount != amount.to_integral_value():
                raise ValueError("Fractional cent")
            data["amount"] = int(amount)
        return data

    def observe(self, action):
        raw = observe_counters(self.db, action, plugins=(CounterPlugin("smtp", self.count), *self.plugins),
                                wait_seconds=self.wait_seconds, ignore=self.ignore)
        return normalize(raw, self.tables)

    def evidence(self, name, action):
        """Run the action once and return its effects, plus what was read from the row."""
        if name not in self.goals:
            raise KeyError(name)
        ids = self.ids()
        if len(set(ids)) != len(ids) or None in ids:
            raise ValueError("Expected unique non-null record identifiers")
        if name == "delete draft":
            if len(ids) != 1:
                raise ValueError("Use one disposable draft")
            before = self._row(ids[0])
            if before.get("status") != "draft" or before.get("deleted") is not None:
                raise ValueError("Expected an active draft")
            items = next(k for k, v in self.tables.items() if v == "item")
            with closing(reader(self.db.as_uri() + "?mode=ro")) as con:
                quoted = items.replace('"', '""')
                links = [r[3] for r in con.execute(f'PRAGMA foreign_key_list("{quoted}")')
                         if r[2].casefold() == self.table.casefold() and r[4] in (None, self.key)]
                cols = {r[1] for r in con.execute(f'PRAGMA table_info("{quoted}")')}
                if not links:
                    conventional = self.table.removesuffix("s") + "_id"
                    if conventional in cols:
                        links = [conventional]
                has_items = False
                if len(links) == 1:
                    link = links[0].replace('"', '""')
                    rows = con.execute(f'SELECT t."{link}" FROM "{quoted}" AS t LIMIT 2').fetchall()
                    has_items = rows == [(ids[0],)]
        effects = self.observe(action)
        if name == "save draft":
            # Only one new record can be read without guessing which one was saved.
            current = self.ids()
            if None in current or len(set(current)) != len(current):
                raise ValueError("Expected unique non-null record identifiers")
            added = set(current).difference(ids)
            effects["status"] = self._row(added.pop()).get("status") if len(added) == 1 else None
        if name == "delete draft":
            if not has_items:
                effects["item.present"] = None
            retained = self.ids() == ids
            after = self._row(ids[0]) if retained else {}
            effects["retained"] = retained
            if not retained:
                effects["trashed"] = False
            elif "deleted" in self.fields:
                effects["trashed"] = after["deleted"] is not None
            else:
                effects["trashed"] = None  # No mapped deletion column, so no evidence.
            for field in self.fields:
                # Compare stored values and types, as the row diff does.
                if retained and field != "deleted" and (
                        (type(after[field]), after[field]) != (type(before[field]), before[field])):
                    effects[field + ".changed"] = True
        return effects

    def check(self, name, action):
        return self.goals[name].check(self.evidence(name, action))
