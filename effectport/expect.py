"""Say what an action should change, run it, and see whether that is what happened.

    with expect("app.db", added("clients", name="Ada Ltd"), mail="unmonitored") as check:
        agent.run("Add a client called Ada Ltd")
    print(check)

What the action says about itself is never used. Use a test copy of the database.
"""
from contextlib import contextmanager
from dataclasses import replace
from math import isfinite

from .plugins import CounterPlugin

from .monitor import ANY, Monitor

__all__ = ["ANY", "Check", "added", "changed", "expect", "removed"]
_DONE = {"add": "added", "remove": "removed", "update": "changed", "create": "created table", "drop": "dropped table"}


def added(table, **fields):
    """One new record with these values."""
    return {"table": table, "op": "add", "after": fields}


def removed(table, **fields):
    """One record with these values is gone."""
    return {"table": table, "op": "remove", "before": fields}


def changed(table, where, **to):
    """One record, found by `where`, now has these values. Nothing else about it may change."""
    return {"table": table, "op": "update", "before": where, "after": to}


class Check:
    """The result, filled in when the `with` block ends."""

    def __init__(self):
        self.verdict, self.reasons, self.report = None, [], None

    @property
    def ok(self):
        """Only a match is ok. Unknown is not."""
        return self.verdict == "match"

    def __str__(self):
        return "\n".join([str(self.verdict).upper(), *(f"  - {reason}" for reason in self.reasons)])


def _reasons(report, expected, actual, changes):
    """The report in words."""
    from .private import Guard
    guard = Guard()

    def safe(values):
        return {key: "[hidden]" if guard.private(key, value) else value for key, value in values.items()}

    actual, expected = safe(actual), safe(expected)
    lines = []
    happened = ", ".join(f"{_DONE[change.op]} 1 in {change.table}" if change.op in ("add", "remove", "update")
                         else f"{_DONE[change.op]} {change.table}" for change in changes) or "nothing"
    for name in report.changed:
        if name == "changes":
            count = expected[name]
            lines.append(f"expected {count} change{'s' * (count != 1)}, but what happened was: {happened}")
        elif name == "mail":
            lines.append(f"expected {expected[name]} emails, and {actual[name]} were sent")
        elif name.endswith(".linked"):
            lines.append(f"the new record in {name.split('.')[1]} does not belong to the other new record")
        elif ".before." in f".{name}":
            lines.append(f"the wrong record: its {name.rsplit('.', 1)[1]} was {actual.get(name)!r}, not {expected[name]!r}")
        else:
            found = "still empty, or already set before" if expected[name] is True else repr(actual.get(name))
            lines.append(f"{name.rsplit('.', 1)[1]}: expected {'a value' if expected[name] is True else repr(expected[name])}, "
                         f"found {found}")
    lines += [f"{name.removeprefix('changed.')} also changed, which was not expected" for name in report.unexpected]
    for name in report.unknown:
        lines.append('email was not measured. Pass mail=Mailbox(), or mail="unmonitored" to leave it out' if name == "mail"
                     else f"{name}: no evidence")
    return lines


@contextmanager
def expect(database, *changes, mail=None, emails=0, ignore=(), wait=0.5,
           counters=(), completed=None, timeout=5, max_bytes=16 * 1024 * 1024):
    """Check what a block of code really changes in a SQLite database.

    `changes` come from `added`, `removed` and `changed`. Anything else that changes is a
    mismatch. `mail` is a running `Mailbox`, or "unmonitored". Without either, the result
    cannot be a match. `ignore` names tables that only keep a log. `wait` gives late saves
    and messages time to arrive, in seconds. Optional (CounterPlugin, expected delta)
    pairs observe dedicated sinks. Pass a threading.Event set after the last job commits.
    The byte budget limits logical SQLite size at each snapshot, not Python heap size.
    """
    if isinstance(ignore, str):
        raise ValueError("List the tables to ignore")
    if not isinstance(timeout, (int, float)) or not isfinite(timeout) or not 0 <= timeout <= 60:
        raise ValueError("Use a completion timeout between zero and 60 seconds")
    if completed is not None and (not callable(getattr(completed, "wait", None)) or completed.is_set()):
        raise ValueError("Use a fresh completion event")
    sources = {}
    for plugin, count in counters:
        if not isinstance(plugin, CounterPlugin) or type(count) is not int or count < 0 or plugin.name in sources:
            raise ValueError("Use unique counters and nonnegative integer counts")
        sources[plugin.name] = (plugin, count)
    left_out = mail == "unmonitored"
    contract = {"action": "run", "effects": list(changes), "ignore": list(ignore), "wait_seconds": wait,
                "mail": "unmonitored" if left_out else emails}
    monitor, check = Monitor(database, contract, None if left_out else mail, max_bytes=max_bytes), Check()
    baseline = {name: plugin.sample() for name, (plugin, _) in sources.items()}
    ticket = monitor.begin_check("run")
    yield check
    done = completed is None or completed.wait(timeout)
    report, *found = monitor.judge(ticket)
    reasons = _reasons(report, *found)
    unknown, different = list(report.unknown), list(report.changed)
    if not done:
        unknown.append("completion")
        reasons.append("background work did not confirm completion")
    for name, (plugin, count) in sources.items():
        start, end = baseline[name], plugin.sample()
        if start is None or end is None or end < start:
            unknown.append("counter." + name)
            reasons.append(f"{name} count unavailable or reset")
        elif end - start != count:
            different.append("counter." + name)
            reasons.append(f"{name} expected {count} events, observed {end - start}")
    check.report = replace(report, changed=tuple(different), unknown=tuple(unknown))
    check.verdict, check.reasons = check.report.verdict, reasons
