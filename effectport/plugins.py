"""Explicit, trusted counter plugins for additional independent evidence."""
from dataclasses import dataclass
from math import isfinite
import re
from time import sleep
from typing import Callable

from .observe import Effects, diff, snapshot


@dataclass(frozen=True)
class CounterPlugin:
    """Read a dedicated cumulative event count. Unavailable readings yield unknown."""
    name: str
    read: Callable[[], int | None] | None

    def __post_init__(self):
        if not isinstance(self.name, str) or not re.fullmatch(r"[a-z][a-z0-9_]*", self.name):
            raise ValueError("Use a lowercase counter name")
        if self.read is not None and not callable(self.read):
            raise TypeError("Supply a callable counter or None")

    def sample(self):
        try:
            value = self.read() if self.read is not None else None
        except OSError:
            return None
        return value if type(value) is int and value >= 0 else None


def observe_counters(db, action, *, plugins, ignore=(), wait_seconds=0):
    """Run once, then collect database effects and counter deltas in the same window."""
    if not isfinite(wait_seconds) or wait_seconds < 0:
        raise ValueError("Use a finite nonnegative observation window")
    if isinstance(ignore, str):
        raise TypeError("Pass a collection of table names")
    excluded = tuple(ignore)
    observers = tuple(plugins)
    names = [plugin.name for plugin in observers]
    before = snapshot(db, ignore=excluded)
    if len(set(names)) != len(names) or set(names).intersection(before):
        raise ValueError("Counter name collides with another evidence source")
    initial = [plugin.sample() for plugin in observers]
    action()
    if wait_seconds:
        sleep(wait_seconds)
    after = snapshot(db, ignore=excluded)
    result = Effects(diff(before, after), ignored=excluded)
    for plugin, start in zip(observers, initial, strict=True):
        if plugin.name in after:
            raise ValueError("New table collides with a counter")
        end = plugin.sample()
        result[plugin.name + ".added"] = (
            end - start if start is not None and end is not None and end >= start else None
        )
    return result
