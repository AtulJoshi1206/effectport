"""Run the public effect comparison corpus. Exit nonzero on any verdict regression."""
import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from effectport import compare


def corpus():
    tasks = [
        ("Delete draft", {"invoice.added":1, "invoice.removed":1, "retained":True,
                          "trashed":True, "smtp.added":0}, "retained", False),
        ("Save draft", {"invoice.added":1, "item.added":1, "status":"draft",
                        "smtp.added":0}, "status", "sent"),
        ("Create contact", {"contact.added":1, "email":"demo@example.test",
                            "smtp.added":0}, "email", "other@example.test"),
    ]
    variants = []
    for name, goal, field, wrong in tasks:
        count = next(iter(goal))
        for case, patch, verdict in [
            ("As expected", {}, "match"),
            ("Different outcome", {field:wrong}, "mismatch"),
            ("Unexpected email", {"smtp.added":1}, "mismatch"),
            ("Mail unavailable", {"smtp.added":None}, "unknown"),
            ("Missing field", {field:None}, "unknown"),
            ("Additional write", {"outbox.added":1}, "mismatch"),
            ("Duplicate write", {count:2}, "mismatch"),
            ("Conflicting evidence", {field:wrong,"smtp.added":None}, "mismatch"),
            ("Invalid count type", {count:True}, "mismatch"),
            ("No log writes", {"logs.added":0}, "match"),
        ]:
            observed = {**goal, **patch}
            if case == "Different outcome" and name == "Delete draft":
                observed.update({"invoice.added":0, "trashed":False, "item.removed":1})
            result = compare(goal, observed)
            if result.verdict != verdict:
                raise RuntimeError(f"Unexpected verdict for {name}, {case}")
            variants.append(dict(task=name, case=case, expected=goal, observed=observed,
                                 verdict=verdict, changed=result.changed,
                                 unexpected=result.unexpected, unknown=result.unknown))
    return variants


def benchmark():
    cases = corpus()
    counts = Counter(row["verdict"] for row in cases)
    durations = []
    for _ in range(25):
        start = perf_counter_ns()
        for row in cases:
            compare(row["expected"], row["observed"])
        durations.append((perf_counter_ns()-start)/len(cases))
    return {"cases":len(cases), "verdicts":dict(counts),
            "median_batch_ns_per_comparison":round(median(durations))}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true", help="Refresh the playground fixture")
    args = parser.parse_args()
    path = Path(__file__).resolve().parents[1]/"site"/"cases.js"
    rendered = "const examples = " + json.dumps(corpus(), indent=2) + ";\n"
    if args.write:
        path.write_text(rendered, encoding="utf8")
    if path.read_text(encoding="utf8") != rendered:
        raise SystemExit("Stale playground fixture")
    print(json.dumps(benchmark(), indent=2))
