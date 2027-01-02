"""Transfer a single-row insert between trusted disposable browser fixtures."""
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from math import isfinite
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from .core import Report, compare
from .private import CHANGED, HIDDEN
from .screen import browser, StepError
from .skill import learn


@dataclass(frozen=True)
class Trial:
    report: Report
    # Only the labels of a verified route, in step order. Never cache a verdict.
    route: tuple[str, ...] = ()


def _contract(source, values, ignored):
    if set(source.skipped).difference(ignored):
        raise ValueError("Review skipped source tables first")
    changes = [c for c in source.changes if c["table"] not in ignored]
    if len(changes) != 1 or changes[0]["op"] != "add" or type(source.mail) is not int or source.mail != 0:
        raise ValueError("Demonstrate one insert with measured zero mail")
    if any(step.get("secret") for step in source.steps):
        raise ValueError("Cannot transfer secret fields")
    skill = learn(source)
    if not values or values.keys() != skill.inputs.keys():
        raise ValueError("Supply all and only recorded fields")
    row = changes[0]["after"]
    for field, info in skill.inputs.items():
        table, _, column = field.partition(".")
        if (table != changes[0]["table"] or row.get(column) != info["example"]
                or info["use"] != "set" or not isinstance(values[field], str)):
            raise ValueError("Only direct text fields are supported")
    fills = []
    for step in skill.steps:
        if (step["do"] not in ("click", "fill") or step.get("accept")
                or step.get("dialog") or step.get("row") or "{" in step["name"]):
            raise ValueError("Only simple form steps are supported")
        if step["do"] == "fill":
            fills.append(step["value"])
    if sorted(fills) != sorted("{" + key + "}" for key in values):
        raise ValueError("Each input must be filled once")
    return skill.steps


def verify_insert(recording, table, fields, *, ignore=()):
    """Check target evidence against required column values and zero mail."""
    if isinstance(ignore, str):
        raise ValueError("Use a collection of reviewed table names")
    ignore = tuple(ignore)
    if not fields or table in ignore:
        raise ValueError("Require fields on a monitored table")
    rows = []
    extra = set()
    for change in recording.changes:
        if change["table"] in ignore:
            continue
        if change["table"] == table and change["op"] == "add":
            rows.append(change["after"])
        else:
            extra.add(f"{change['table']}.{change['op']}")
    expected = {"inserts": 1, "mail": 0}
    observed = {"inserts": len(rows), "mail": recording.mail}
    if len(rows) == 1:
        for key, value in fields.items():
            expected["field." + key] = value
            found = rows[0].get(key)
            # A hidden value cannot be compared, so it is missing evidence.
            observed["field." + key] = None if found in (HIDDEN, CHANGED) else found
    result = compare(expected, observed)
    report = Report(result.changed, tuple(sorted(extra)), result.unknown)
    return report.coverage(recording.skipped, ignore)


def replay_insert(source, factory, values, *, table, columns, aliases=None,
                  ignore=(), route=(), wait=0.5):
    """Run a reviewed demonstration on a fresh local app. See docs/replay.md."""

    steps = _contract(source, values, ignore)
    if (columns.keys() != values.keys() or len(set(columns.values())) != len(values)
            or table in ignore or not isfinite(wait) or wait < 0 or (route and len(route) != len(steps))):
        raise ValueError("Invalid target mapping or observation settings")
    fields = {columns[key]: value for key, value in values.items()}
    used = []
    with _fixture(factory) as (app, recorder):
        page = recorder.page
        for index, step in enumerate(steps):
            name = step["name"]
            choices = set((aliases or {}).get(name, ())) | {name}
            if route:
                choices.add(route[index])
            matches = []
            for label in choices:
                target = page.get_by_role(step["role"], name=label, exact=True)
                if target.count() > 1:
                    raise StepError(f"Ambiguous label at step {index + 1}")
                if target.is_visible():
                    matches.append((label, target))
            if len(matches) != 1:
                raise StepError(f"Step {index + 1} needs one visible control")
            label, target = matches[0]
            used.append(label)
            if step["do"] == "fill":
                target.fill(values[step["value"][1:-1]])
            else:
                target.click()
            if not recorder.screen.settle():
                raise StepError("Page did not settle")
            if recorder.screen.asked:
                raise StepError("Unexpected confirmation")
        result = verify_insert(recorder.stop(wait), table, fields, ignore=ignore)
    return Trial(result, tuple(used) if result.verdict == "match" else ())


@contextmanager
def _fixture(factory):
    from .record import Recorder
    with TemporaryDirectory() as root, factory(root) as app:
        # macOS reaches its temporary folder through a link, so compare real paths.
        url = urlsplit(app.origin)
        if (url.scheme != "http" or url.hostname != "127.0.0.1" or not url.port
                or app.origin != f"http://127.0.0.1:{url.port}"
                or not Path(app.db).resolve().is_relative_to(Path(root).resolve())):
            raise ValueError("Use a dedicated loopback app and temporary database")
        with browser(app.origin) as page:
            # Guard the browser too. App-side network access still needs isolation.
            page.context.route("**/*", lambda request: (
                request.continue_() if request.request.url.startswith(app.origin + "/")
                else request.abort()))
            recorder = Recorder(page, app.db, mail=getattr(app, "mail", None))
            recorder.screen.open("/")
            recorder.start()
            yield app, recorder
