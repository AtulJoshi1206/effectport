"""Transfer one demonstrated email edit or retained draft removal in disposable apps."""
from math import isfinite
from .automatic import _choose, _controls, _reveal
from .core import compare
from .replay import _fixture
from .screen import StepError


def _intent(source, ignore):
    if set(source.skipped).difference(ignore):
        raise ValueError("Review skipped source tables first")
    changes = [c for c in source.changes if c["table"] not in ignore]
    if (len(changes) != 1 or changes[0]["op"] != "update"
            or type(source.mail) is not int or source.mail != 0
            or any(s.get("secret") or s.get("accept") for s in source.steps)):
        raise ValueError("Require one reviewed update with measured zero mail")
    change = changes[0]
    old, new = change["before"], change["after"]
    fields = _changed(old, new) - {"updated_at"}
    fills = [s.get("value") for s in source.steps if s["do"] == "fill"]
    clicks = [s["name"].casefold() for s in source.steps if s["do"] == "click"]
    if (len(fields) == 1 and next(iter(fields)) in {"email", "contact_email"}
            and fills == [new[next(iter(fields))]] and clicks and clicks[-1] in {"save changes", "update", "save"}):
        return change["table"], "email"
    if (fields == {"deleted_at"} and old["deleted_at"] is None and new["deleted_at"]
            and old.get("status") == "draft" and not fills and clicks
            and clicks[-1] in {"delete", "move to bin", "yes, move it", "move to trash"}):
        return change["table"], "trash"
    raise ValueError("Unsupported demonstrated change")


def _changed(old, new):
    return {k for k in old.keys() | new.keys() if k not in old or k not in new
            or type(old[k]) is not type(new[k]) or old[k] != new[k]}


def _click(scope, role, labels):
    visible = [scope.get_by_role(role, name=name, exact=True) for name in labels]
    found = [item for item in visible if item.count()]
    if len(found) != 1 or found[0].count() != 1:
        raise StepError("Missing or ambiguous action")
    found[0].click()


def transfer_change(source, factory, *, identity, value=None, ignore=(), wait=0.5):
    """Apply a recorded intent to one uniquely identified visible record, then verify."""
    if isinstance(ignore, str) or not isinstance(identity, str) or not identity.strip() or not isfinite(wait) or wait < 0:
        raise ValueError("Specify an identity and a finite observation window")
    ignore = tuple(ignore)
    owner, kind = _intent(source, ignore)
    editing = kind == "email"
    if (editing and (not isinstance(value, str) or not value.strip())) or (not editing and value is not None):
        raise ValueError("Supply a new value only for email changes")
    with _fixture(factory) as (_, rec):
        table = _choose(owner, [t for t in rec.before if t not in ignore])
        rows = rec.before[table]
        if not rows:
            raise StepError("Empty target")
        columns = list(next(iter(rows.values())))
        lookup = _choose("name" if editing else "number", columns)
        field = _choose("email", columns) if editing else "deleted_at"
        matches = [(key, row) for key, row in rows.items() if row[lookup] == identity]
        if len(matches) != 1:
            raise StepError("Expected one record")
        key, old = matches[0]
        if editing and old[field] == value:
            raise StepError("No change requested")
        if not editing and (old.get("status") != "draft" or field not in old or old[field] is not None):
            raise StepError("Expected an active draft with a deletion marker")

        page = rec.page
        section = _choose(owner, _controls(page, "link"), click=True)
        _click(page, "link", [section])
        listing = page.url
        target = page.get_by_role("row").filter(has=page.get_by_text(identity, exact=True))
        if target.count() != 1:
            raise StepError("Expected one visible target row")
        if editing:
            _click(target, "link", ["Edit", "Change details"])
            label = _reveal(page, "email", _controls(page, "textbox"))
            control = page.get_by_role("textbox", name=label, exact=True)
            if control.count() != 1 or control.input_value() != old[field]:
                raise StepError("Form disagrees with stored email")
            control.fill(value)
            _click(page, "button", ["Save changes", "Update", "Save"])
        else:
            _click(target, "link", [identity])
            if page.get_by_role("heading", name=identity, exact=True).count() != 1:
                raise StepError("Draft identity changed")
            _click(page, "button", ["Delete", "Move to bin", "Move to trash"])
            dialog = page.get_by_role("dialog")
            if dialog.count() == 1:
                _click(dialog, "button", ["Delete", "Yes, move it", "Move to trash"])
            # Reload the original listing without transient redirect parameters.
            page.goto(listing)
        evidence = rec.stop(wait)
        if rec.screen.asked:
            raise StepError("Unexpected native dialog")

        effects = [c for c in evidence.changes if c["table"] not in ignore]
        expected = {"updates":1, "mail":0, "target":True, "value":True}
        actual = {"updates":len(effects), "mail":evidence.mail}
        if len(effects) == 1:
            change = effects[0]
            actual["target"] = (change["op"] == "update" and change["table"] == table
                                and tuple(change["key"]) == key)
            if actual["target"]:
                new = change["after"]
                actual["value"] = new[field] == value if editing else bool(new[field])
                for extra in _changed(old, new) - {field, "updated_at"}:
                    actual["changed." + extra] = True
        if not editing:
            expected["absent"] = True
            actual["absent"] = (target.count() == 0 if page.url == listing
                                and page.get_by_role("table").count() == 1 else None)
        from .observe import Effects
        return compare(expected, Effects(actual, ignored=ignore)).coverage(evidence.skipped)
