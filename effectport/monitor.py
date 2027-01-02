"""Single-flight SQLite checks owned by the launching process."""
from dataclasses import asdict
from pathlib import Path
from secrets import token_urlsafe
import sqlite3
from threading import Lock

from .changes import diff, read
from .core import compare


class Monitor:
    def __init__(self, database, contract):
        self.db = Path(database).resolve(strict=True)
        contract = dict(contract)
        exclusions = contract.pop("ignore", [])
        if (not isinstance(exclusions, list)
                or any(not isinstance(n, str) or not n for n in exclusions)
                or contract["table"] in exclusions):
            raise ValueError("Invalid operator exclusions")
        self.ignore = frozenset(exclusions)
        op = contract["op"]
        sides = {"add": ("after",), "remove": ("before",), "update": ("before", "after")}
        if op not in sides or set(contract) != {"action", "table", "op", *sides[op]}:
            raise ValueError("Supply one action, table, operation and required row fields")
        for name in ("table", "action"):
            if not isinstance(contract[name], str) or not contract[name].strip():
                raise ValueError("Missing table or action")
        self.fields = {}
        for side in sides[op]:
            compare(contract[side], {})
            self.fields[side] = dict(contract[side])
        self.op, self.table, self.action = op, contract["table"], contract["action"]
        self.lock = Lock()
        self.pending = None

    def begin_check(self, action: str) -> str:
        """Start the operator's configured action. Return a one-use ID."""
        with self.lock:
            if action != self.action or self.pending is not None:
                raise ValueError("Unknown action or already active")
            before = read(self.db)
            if self.table not in before:
                raise ValueError("Target is unavailable")
            ticket = token_urlsafe(24)
            self.pending = ticket, before
            return ticket

    def finish_check(self, id: str) -> dict:
        """Consume an ID and compare independently observed database changes."""
        with self.lock:
            if not self.pending or self.pending[0] != id:
                raise ValueError("Invalid or consumed ID")
            _, before = self.pending
            self.pending = None
            try:
                after = read(self.db)
            except (OSError, sqlite3.Error, ValueError):
                result = compare({"database": True}, {}).coverage(before.derived, self.ignore)
            else:
                result = self._report(before, after)
            return {"verdict": result.verdict, **asdict(result)}

    def _report(self, before, after):
        changes = [c for c in diff(before, after) if c.table not in self.ignore]
        expected, actual = {"changes": 1}, {"changes": len(changes)}
        if len(changes) == 1:
            change = changes[0]
            expected.update(table=self.table, op=self.op)
            actual.update(table=change.table, op=change.op)
            for side, fields in self.fields.items():
                row = getattr(change, side) or {}
                for name, value in fields.items():
                    key = side + "." + name
                    expected[key] = value
                    actual[key] = row.get(name)
            if change.op == self.op == "update":
                for name in set(change.columns) - self.fields["after"].keys():
                    actual["changed." + name] = True
        return compare(expected, actual).coverage(before.derived + after.derived, self.ignore)
