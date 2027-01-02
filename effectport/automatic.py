"""Discover a text-insert route from schema and visible controls before writing."""
from functools import lru_cache
import json
from ._json import loads
from pathlib import Path
from math import isfinite
import re

from .replay import _contract, _fixture, verify_insert, Trial
from .screen import StepError
from .transfer import describe

# English concepts shared across applications. No selectors or per-app profiles.
_WORD = {"contact": "customer", "client": "customer", "new": "create", "add": "create", "save": "create",
         "organisation": "organization", "e-mail": "email", "bill": "invoice", "reference": "number",
         "title": "name"}
_UNSAFE = {"delete", "remove", "send", "publish", "pay", "invite", "submitpayment",
           "archive", "share", "export", "charge", "notify", "email"}


def _words(label):
    label = re.sub(r"([a-z])([A-Z])", r"\1 \2", label).lower().replace("e-mail", "email").replace("address book", "contact")
    words = [w.removesuffix("s") if w.endswith("s") and not w.endswith("ss") else w
             for w in re.findall("[a-z0-9]+", label)]
    return frozenset(_WORD.get(w, w) for w in words)


def _choose(label, candidates, *, click=False):
    query = _words(label)
    scored = []
    for candidate in candidates:
        words = _words(candidate)
        if not words or (click and words & _UNSAFE):
            continue
        common = query & words
        if not common or ("create" in query) != ("create" in words):
            continue
        # A shared verb alone is insufficient if the candidate names another entity.
        if common == {"create"} and len(query) > 1 and len(words) > 1:
            continue
        scored.append(((candidate.casefold() == label.casefold(),
                        len(common) / len(query | words)), candidate))
    scored.sort(reverse=True)
    if not scored or (len(scored) > 1 and scored[0][0] == scored[1][0]):
        raise StepError("No unique semantic match")
    return scored[0][1]


@lru_cache(maxsize=128)
def _mapping(schema, fields):
    """Immutable key includes all eligible names. Values and verdicts never enter."""
    owners = {field.split(".", 1)[0] for field in fields}
    if len(owners) != 1:
        raise StepError("Expected one source table")
    owner = owners.pop()
    if any(_words(owner) & _words(name) for name, _ in schema):
        table = _choose(owner, [name for name, _ in schema])
    else:
        # A structural fallback needs a unique, exact field set apart from id.
        required = {field.split(".", 1)[1] for field in fields}
        candidates = [name for name, cols in schema if set(cols) - {"id"} == required]
        if len(candidates) != 1:
            raise StepError("No unique schema match")
        table = candidates[0]
    target = dict(schema)[table]
    cols = tuple(_choose(field.split(".", 1)[1], target) for field in fields)
    if len(set(cols)) != len(cols):
        raise StepError("Ambiguous destination columns")
    return table, cols


def mapping_cache():
    """Return standard hit, miss and capacity counters."""
    return _mapping.cache_info()


def _controls(page, role):
    return page.get_by_role(role).evaluate_all("""nodes => nodes.flatMap(node => {
        const info = window.__effectport.describe(node);
        if (!node.getClientRects().length || info.disabled || info.secret || !info.name) return [];
        return [info.name];
    })""")


def _reveal(page, query, visible):
    """Only open a native disclosure containing a unique matching text field."""
    hidden = page.locator("details:not([open]) input")
    candidates = hidden.evaluate_all("""nodes => nodes.map(node => {
        const info = window.__effectport.describe(node);
        if (info.role !== 'textbox' || info.secret || info.disabled) return '';
        return info.name;
    })""")
    label = _choose(query, visible + candidates)
    if label in candidates:
        section = hidden.nth(candidates.index(label)).locator("xpath=ancestor::details[1]")
        summary = section.locator(":scope > summary")
        if summary.count() != 1 or not summary.is_visible():
            raise StepError("Cannot reveal hidden field")
        summary.click()
        return _choose(query, _controls(page, "textbox"))
    return label


def save_route(trial, path):
    """Create a new label file only for a verified trial. Never overwrite a prior result."""
    if trial.report.verdict != "match" or not trial.route:
        raise ValueError("No verified route")
    with Path(path).open("x", encoding="utf8") as out:
        json.dump(list(trial.route), out)


def load_route(path):
    labels = loads(Path(path).read_text(encoding="utf8"))
    if not isinstance(labels, list) or not labels or not all(
            isinstance(label, str) and label.strip() for label in labels):
        raise ValueError("Invalid route")
    return tuple(labels)


def transfer_insert(source, factory, values, *, ignore=(), wait=0.5, route=()):
    """Infer one insert in a disposable app. Return a route only after verification."""
    steps = _contract(source, values, ignore)
    if not isfinite(wait) or wait < 0 or (route and len(route) != len(steps)):
        raise ValueError("Invalid wait or route")
    if any(step["role"] not in (("textbox",) if step["do"] == "fill" else ("link", "button"))
           for step in steps):
        raise ValueError("Only links, buttons and textboxes are supported")
    fields = tuple(sorted(values))
    used = []
    with _fixture(factory) as (app, recorder):
        schema = tuple(sorted((t, tuple(sorted(cols))) for t, cols in describe(app.db).items()
                              if t not in ignore and not t.startswith("sqlite_")
                              and t not in recorder.before.derived))
        table, columns = _mapping(schema, fields)
        expected = dict(zip(columns, (values[field] for field in fields)))
        for i, step in enumerate(steps):
            page = recorder.page
            names = _controls(page, step["role"])
            click = step["do"] == "click"
            query = step["name"]
            if click and step["role"] == "link":
                owner = fields[0].split(".", 1)[0]
                if _words(query) == {"create"}:
                    query += " " + table
                elif _words(query) == _words(owner):
                    query = table
            label = _choose(query, names, click=True) if click else _reveal(page, query, names)
            # A previously verified label must never override new ambiguity.
            if route and route[i] in names and label != route[i]:
                raise StepError("Previous control conflicts with current evidence")
            target = page.get_by_role(step["role"], name=label, exact=True)
            if target.count() != 1 or not target.is_visible():
                raise StepError("Ambiguous or missing control")
            if click:
                target.click()
            else:
                target.fill(values[step["value"][1:-1]])
            used.append(label)
            if not recorder.screen.settle() or recorder.screen.asked:
                raise StepError("Unexpected dialog or unsettled page")
        report = verify_insert(recorder.stop(wait), table, expected, ignore=ignore)
    return Trial(report, tuple(used) if report.verdict == "match" else ())
