"""Single-flight checks of a SQLite database and a test mail server, owned by the launching process."""
from dataclasses import asdict
from itertools import permutations
from pathlib import Path
from secrets import token_urlsafe
import sqlite3
from threading import Lock
from time import sleep

from .changes import diff, read
from .core import compare
from .times import clock

SIDES = {"add": ("after",), "remove": ("before",), "update": ("before", "after")}
MOST = 6  # Expected changes in one contract. Pairing them tries every order.


ANY = object()  # In a contract: a field that was empty and now holds something, such as a date.


def _plain(value):
    """A stored value as a contract can write it. SQLite keeps 375 as 375.0 in a REAL column."""
    if isinstance(value, float):
        return int(value) if value.is_integer() else repr(value)
    return "<binary>" if isinstance(value, bytes) else value


class Monitor:
    """Checks one action against the changes its operator expects.

    A contract names one change, or lists several under "effects" for a record that
    is saved together with others, such as an invoice and its lines. It expects no
    email unless "mail" says how many. Without a mail server to ask, that is unknown,
    unless "mail" is "unmonitored", which every result then lists under ignored.
    """

    def __init__(self, database, contract, mail=None, *, max_bytes=None):
        if max_bytes is not None and (type(max_bytes) is not int or max_bytes <= 0):
            raise ValueError("Use a positive byte budget")
        self.max_bytes = max_bytes
        self.db = Path(database).resolve(strict=True)
        contract = dict(contract)
        exclusions = contract.pop("ignore", [])
        self.action = contract.pop("action", None)
        if not isinstance(self.action, str) or not self.action.strip():
            raise ValueError("Missing table or action")
        self.mail, self.sends = mail, contract.pop("mail", 0)
        if self.sends == "unmonitored":
            if mail is not None:
                raise ValueError("A mail server is running, so its count cannot be left out")
        elif type(self.sends) is not int or self.sends < 0:
            raise ValueError('Expect a number of messages, or "unmonitored"')
        self.wait = contract.pop("wait_seconds", 0.5)
        if isinstance(self.wait, bool) or not isinstance(self.wait, (int, float)) or not 0 <= self.wait <= 60:
            raise ValueError("Wait from 0 to 60 seconds")
        effects = contract.pop("effects") if "effects" in contract else [contract]
        if effects != [contract] and contract:
            raise ValueError("List every change under effects, or describe a single one")
        if not isinstance(effects, list) or not 1 <= len(effects) <= MOST:
            raise ValueError(f"Describe one to {MOST} changes")
        self.effects = [self._effect(effect) for effect in effects]
        self.tables = {effect["table"] for effect in self.effects}
        if (not isinstance(exclusions, list) or any(not isinstance(n, str) or not n for n in exclusions)
                or self.tables.intersection(exclusions)):
            raise ValueError("Invalid operator exclusions")
        self.ignore = frozenset(exclusions)
        self.lock = Lock()
        self.pending = None

    @staticmethod
    def _effect(effect):
        op = effect.get("op") if isinstance(effect, dict) else None
        if op not in SIDES or set(effect) != {"table", "op", *SIDES[op]}:
            raise ValueError("Supply one action, table, operation and required row fields")
        if not isinstance(effect["table"], str) or not effect["table"].strip():
            raise ValueError("Missing table or action")
        for side in SIDES[op]:
            if not isinstance(effect[side], dict):
                raise ValueError("Provide a mapping of field names")
            compare({name: True if value is ANY else value for name, value in effect[side].items()}, {})
        return {**effect, **{side: dict(effect[side]) for side in SIDES[op]}}

    def begin_check(self, action: str) -> str:
        """Start the operator's configured action. Return a one-use ID."""
        with self.lock:
            if action != self.action or self.pending is not None:
                raise ValueError("Unknown action or already active")
            before = read(self.db, max_bytes=self.max_bytes)
            if not self.tables <= before.keys():
                raise ValueError("Target is unavailable")
            ticket = token_urlsafe(24)
            self.pending = ticket, before, len(self.mail.messages) if self.mail else 0
            return ticket

    def finish_check(self, id: str) -> dict:
        """Consume an ID and compare independently observed database changes and email."""
        result = self.judge(id)[0]
        return {"verdict": result.verdict, **asdict(result)}

    def judge(self, id):
        """The report, with what was expected, what was found and every change. Not for the AI to see."""
        with self.lock:
            if not self.pending or self.pending[0] != id:
                raise ValueError("Invalid or consumed ID")
            _, before, sent = self.pending
            self.pending = None
            # Saves and messages that follow an action a moment later belong to it.
            sleep(self.wait)
            try:
                after = read(self.db, max_bytes=self.max_bytes)
            except (OSError, sqlite3.Error, ValueError):
                return compare({"database": True}, {}).coverage(before.derived, self.ignore), {"database": True}, {}, []
            return self._report(before, after, self._messages(sent))

    def _messages(self, start):
        """Messages since the start. None arriving is evidence only if one has arrived before."""
        if self.mail is None:
            return None
        found = len(self.mail.messages) - start
        return found if found or start or self.mail.proven else None

    def _report(self, before, after, messages):
        routine, changes = set(), []
        for change in diff(before, after):
            if change.table in self.ignore:
                continue
            times = self._times(change)
            routine |= {f"{change.table}.{name}" for name in times}
            # A record whose only change is its "last changed" time was not edited.
            if change.op != "update" or set(change.columns) - times:
                changes.append(change)
        count = len(self.effects)
        expected, actual = {"changes": count}, {"changes": len(changes)}
        if len(changes) == count:
            order = max(permutations(changes), key=lambda order: sum(
                self._fits(effect, change) for effect, change in zip(self.effects, order)))
            for number, (effect, change) in enumerate(zip(self.effects, order), 1):
                label = "" if count == 1 else f"{number}.{effect['table']}."
                self._compare(effect, change, label, expected, actual)
            self._links(order, after, expected, actual)
        if self.sends == "unmonitored":
            routine.add("mail")
        else:
            expected["mail"], actual["mail"] = self.sends, messages
        report = compare(expected, actual).coverage(before.derived + after.derived, self.ignore)
        # Listed with the exclusions, so nothing that was set aside goes unseen.
        return report.coverage((), routine), expected, actual, changes

    def _times(self, change):
        """Columns of an update that only record when it happened, unless a contract names them."""
        named = {name for effect in self.effects if effect["table"] == change.table
                 for side in SIDES[effect["op"]] for name in effect[side]}
        return {name for name in change.columns if name not in named
                and clock(change.before.get(name), change.after[name], name)}

    @staticmethod
    def _fits(effect, change):
        """How well a change fits an effect, to pair several of each."""
        if (effect["table"], effect["op"]) != (change.table, change.op):
            return 0
        return 1 + sum(value is ANY or _plain((getattr(change, side) or {}).get(name)) == value
                       for side in SIDES[effect["op"]] for name, value in effect[side].items())

    def _compare(self, effect, change, label, expected, actual):
        expected.update({label + "table": effect["table"], label + "op": effect["op"]})
        actual.update({label + "table": change.table, label + "op": change.op})
        for side in SIDES[effect["op"]]:
            row = getattr(change, side) or {}
            for name, value in effect[side].items():
                if value is ANY:
                    was = (change.before or {}).get(name) if side == "after" else None
                    expected[f"{label}{side}.{name}"] = True
                    actual[f"{label}{side}.{name}"] = None if name not in row else (
                        row[name] not in (None, "", 0) and was in (None, "", 0))
                    continue
                expected[f"{label}{side}.{name}"] = value
                actual[f"{label}{side}.{name}"] = _plain(row.get(name))
        if change.op == effect["op"] == "update":
            for name in set(change.columns) - effect["after"].keys() - self._times(change):
                actual[f"{label}changed.{name}"] = True

    def _links(self, order, after, expected, actual):
        """New records saved together must belong together. A stray line is not part of an invoice."""
        added = [(number, change) for number, change in enumerate(order, 1) if change.op == "add"]
        for number, change in added if len(added) > 1 else ():
            label = f"{number}.{change.table}.linked"
            others = [(other, owner) for other, owner in added if other != number and owner.table != change.table]
            points = [(column, owner, target) for column, (table, target) in after.links.get(change.table, {}).items()
                      for _, owner in others if owner.table == table]
            if points:
                expected[label] = True
                actual[label] = any(change.after[column] is not None and change.after[column] == (
                    owner.after.get(target) if target else owner.key[0]) for column, owner, target in points)
            elif not any(owner_table == change.table for _, owner in others
                         for owner_table, _ in after.links.get(owner.table, {}).values()):
                # Nothing declares how these tables relate, so nobody can tell.
                expected[label], actual[label] = True, None
