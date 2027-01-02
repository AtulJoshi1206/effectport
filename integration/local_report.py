"""Validate and summarize a complete three-arm action-ranking trial."""
import json
from itertools import product
from math import isfinite
from pathlib import Path
import sys

APPS = ("flask_app", "django_app")
TASKS = ("add client", "change email", "delete draft")
MODES = ("names", "plain", "skill")


def summarize(rows):
    remaining = set(product(APPS, TASKS, MODES, range(10)))
    groups = {key: [] for key in MODES}
    for row in rows:
        mode = row["mode"]
        key = row["app"], row["task"], mode, row["repetition"]
        if key not in remaining:
            raise ValueError(f"Unexpected or repeated trial {key}")
        remaining.remove(key)
        if row["verdict"] not in ("match", "mismatch", "unknown"):
            raise ValueError("Invalid verdict")
        if row["wrong_write"] is not bool(row["writes"] and row["verdict"] == "mismatch"):
            raise ValueError("Inconsistent write count")
        if row["verdict"] == "match" and not row["writes"]:
            raise ValueError("These tasks require a write")
        if type(row["tokens"]) is not int or row["tokens"] < 0 or (mode == "names" and row["tokens"]):
            raise ValueError("Invalid model token count")
        if not isfinite(row["seconds"]) or row["seconds"] < 0:
            raise ValueError("Invalid clock")
        groups[mode].append(row)
    if remaining:
        raise ValueError(f"Missing {len(remaining)} trials")
    return {mode: dict(matches=sum(x["verdict"] == "match" for x in group),
                       wrong_writes=sum(x["wrong_write"] for x in group),
                       unknown=sum(x["verdict"] == "unknown" for x in group),
                       errors=sum(x["steps"][-1:] in (["Error"], ["TimeoutError"]) for x in group),
                       seconds=round(sum(x["seconds"] for x in group), 2),
                       tokens=sum(x["tokens"] for x in group)) for mode, group in groups.items()}


if __name__ == "__main__":
    with Path(sys.argv[1]).open(encoding="utf-8") as stream:
        print(json.dumps(summarize(map(json.loads, stream)), indent=2))
