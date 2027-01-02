"""Compare normalized effects from isolated workflow runs."""
from dataclasses import dataclass
from typing import Mapping

Value = str | int | bool


@dataclass(frozen=True)
class Report:
    changed: tuple[str, ...]
    unexpected: tuple[str, ...]
    unknown: tuple[str, ...]

    ignored: tuple[str, ...] = ()
    skipped: tuple[str, ...] = ()

    def coverage(self, skipped, ignore=()):
        """Keep every unobserved table visible, including reviewed exclusions."""
        if isinstance(ignore, str) or isinstance(skipped, str):
            raise ValueError("Specify table names as a collection")
        ignored = set(ignore) | set(self.ignored)
        names = set(skipped) | set(self.skipped)
        missing = set(self.unknown) | {"table." + name for name in names - ignored}
        return Report(self.changed, self.unexpected, tuple(sorted(missing)),
                      tuple(sorted(ignored)), tuple(sorted(names)))

    @property
    def verdict(self) -> str:
        if self.changed or self.unexpected:
            return "mismatch"
        return "unknown" if self.unknown else "match"


def compare(expected: Mapping[str, Value],
            observed: Mapping[str, Value | None]) -> Report:
    """Missing evidence is unknown. Extra observations require review."""
    if not isinstance(expected, Mapping) or not isinstance(observed, Mapping):
        raise ValueError("Effects must be mappings")
    if not expected:
        raise ValueError("Specify at least one required effect")
    for record, allow_unknown in ((expected, False), (observed, True)):
        for key, value in record.items():
            if type(key) is not str or not key.strip():
                raise ValueError("Effect names must be nonempty strings")
            if value is None and allow_unknown:
                continue
            if type(value) not in (str, int, bool):
                raise ValueError("Use strings, integer units or booleans")

    changed, unknown = [], []
    for key, target in sorted(expected.items()):
        actual = observed.get(key)
        if actual is None:
            unknown.append(key)
        elif type(actual) is not type(target) or actual != target:
            changed.append(key)
    unexpected = []
    for key in observed.keys() - expected.keys():
        value = observed[key]
        if value is None:
            unknown.append(key)
        elif type(value) is int and value == 0 and key.endswith((".added", ".removed")):
            continue  # Only these reserved counts mean no change.
        else:
            unexpected.append(key)
    return Report(tuple(changed), tuple(sorted(unexpected)), tuple(sorted(unknown)),
                  getattr(observed, "ignored", ()))


@dataclass(frozen=True)
class Action:
    """A portable action name and its required effects, independent of the UI."""
    name: str
    expected: Mapping[str, Value]

    def __post_init__(self):
        from types import MappingProxyType

        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("Specify an action name")
        compare(self.expected, {})
        object.__setattr__(self, "expected", MappingProxyType(dict(self.expected)))

    def check(self, observed: Mapping[str, Value | None]) -> Report:
        return compare(self.expected, observed)

    def to_dict(self) -> dict:
        return {"name": self.name, "expected": dict(self.expected)}
