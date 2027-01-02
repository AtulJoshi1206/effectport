"""Keep a way that worked, follow it again without a model, and repair it when the app changes.

A route is only ever saved after `verify` gave a match, and repairing one never touches
what the skill expects: the same expected result is used before and after, and that is checked.
"""
import json
import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import perform
from .screen import StepError
from .skill import number, shown
from .verify import Profile


class Broken(StepError):
    """A saved step no longer fits the screen."""

    def __init__(self, place, step, reason):
        super().__init__(f"step {place + 1} ({step['do']} {step.get('role', '')} \"{step.get('name', '')}\"): {reason}")
        self.place, self.step = place, step


@dataclass
class Route:
    """Steps for one skill in one app, with inputs in braces, and where that app keeps things."""
    steps: list
    profile: dict
    skill: str  # Fingerprint of the expected result this route was verified against.
    repairs: list = field(default_factory=list)

    def save(self, path):
        """Replace the file in one move, so a crash leaves the old route rather than half a new one."""
        part = Path(f"{path}.part")
        part.write_text(json.dumps(asdict(self), indent=1) + "\n", encoding="utf-8")
        os.replace(part, path)

    @classmethod
    def load(cls, path):
        return cls(**json.loads(Path(path).read_text(encoding="utf-8")))


def generalise(steps, inputs):
    """Put inputs back in place of the values that were used, so the route works with others."""
    given = sorted(((name, str(value)) for name, value in inputs.items() if value not in (None, "")),
                   key=lambda item: -len(item[1]))
    made = []
    for step in steps:
        new = {key: step[key] for key in ("do", "role", "name", "in", "key", "accept") if step.get(key)}
        if step["do"] in ("fill", "select"):
            name = next((name for name, value in given if value == step["value"] or (
                number(value) is not None and number(value) == number(step["value"]))), None)
            new["value"] = "{" + name + "}" if name else step["value"]
        else:
            text = f"{step.get('name', '')} {step.get('in', '')}"
            row = [name for name, value in given if len(value) >= 3 and (value in text or shown(value, text))]
            if row and ("row " in step.get("in", "") or any(
                    value in step.get("name", "") for name, value in given if name in row)):
                # A record is recognised by the given values it shows, not by its number or dates.
                new["shows"] = row
                for name, value in given:
                    new["name"] = new.get("name", "").replace(value, "{" + name + "}")
        # A dialog may be named after its record, such as "Edit Cobalt Dental".
        new["in"] = _place(new.get("in", ""))
        for name, value in given:
            if len(value) >= 3:
                new["in"] = new["in"].replace(value, "{" + name + "}")
        made.append({key: value for key, value in new.items() if value})
    return made


def _place(text):
    """Where an element sits, without the text of its row, which changes with the data."""
    return re.sub(r'row ".*?"( in |$)', "", text)


def _plain(text):
    return re.sub(r"[^\w@.$%+]+", " ", text.casefold()).strip()


def _pattern(name):
    """What a numbered name starts with, such as DRAFT- or #. None for a name without a number."""
    found = re.match(r"(\D*)\d", name)
    return f"{found[1].strip().casefold()}0" if found else None


def _filled(text, given):
    return re.sub(r"\{(.+?)\}", lambda m: given.get(m[1], m[0]), text)


def locate(screen, step, given):
    """The one element a saved step means, or the reason there is none."""
    screen.look()
    seen = screen._call("() => window.__effectport.refs.map(window.__effectport.describe)")
    fits = [(ref, item) for ref, item in enumerate(seen, 1) if item["role"] == step.get("role") and not item.get("disabled")]
    values = [given[name] for name in step.get("shows", ())]
    if values:
        fits = [(ref, item) for ref, item in fits
                if all(value in (text := f"{item['name']} {item['in']}") or shown(value, text) for value in values)]
        wanted = step.get("name", "")
        if "{" not in wanted:
            same = [(ref, item) for ref, item in fits if _plain(item["name"]) == _plain(wanted)]
            # A link named DRAFT-745a8d carries its record's own number, so only its pattern can match.
            fits = same or [(ref, item) for ref, item in fits if _pattern(wanted) and _pattern(item["name"]) == _pattern(wanted)]
        # The same record may be linked from its name and its number. Either one opens it.
        if len(fits) > 1 and len({item["in"] for _, item in fits}) == 1:
            fits = fits[:1]
    else:
        fits = [(ref, item) for ref, item in fits if _plain(item["name"]) == _plain(step.get("name", ""))]
        where = _filled(step.get("in", ""), given)
        near = [(ref, item) for ref, item in fits if _place(item["in"]) == where]
        fits = near or fits
    if len(fits) != 1:
        return None, "nothing on screen fits it" if not fits else f"{len(fits)} elements fit it"
    return fits[0][0], None


def follow(screen, route, inputs, *, steps=None):
    """Carry out a saved route without a model. Stops at the first step that does not fit."""
    given = {name: str(value) for name, value in inputs.items() if value not in (None, "")}
    done = []
    for place, step in enumerate(route.steps if steps is None else steps):
        missing = [name for name in step.get("shows", ()) if name not in given]
        value = _filled(step.get("value", ""), given)
        if missing or "{" in value:
            raise Broken(place, step, f"it needs a value for {(missing or [value])[0]}")
        ref, reason = (None, None) if step["do"] == "press" and not step.get("role") else locate(screen, step, given)
        if reason and done and done[-1]["do"] == "fill":
            # Suggestions may cover the form until the field is left, as a person would leave it.
            screen.page.keyboard.press("Tab")
            ref, reason = locate(screen, step, given)
        for _ in range(3):
            if not reason:
                break
            # A page may show its frame first and fill it in later.
            screen.page.wait_for_timeout(700)
            ref, reason = locate(screen, step, given)
        if reason:
            raise Broken(place, step, reason)
        try:
            done.append(screen.do(step["do"], ref, value=value, key=step.get("key", ""), accept=bool(step.get("accept"))))
        except StepError as error:
            raise Broken(place, step, str(error)) from None
    return done


def repair(title, skill, route, inputs, model, attempt, *, limit=3):
    """Find a new way with a model, each try in a fresh app, and keep it only if it is a match.

    `attempt(act)` starts a fresh sandbox, calls `act(screen)`, and returns what `verify` says,
    so each try begins from the same data. Returns the new route, or None, and every try made.
    """
    expected, tries = skill.fingerprint(), []
    if route.skill != expected:
        raise ValueError("This route was verified against another expected result")
    given = {name: value for name, value in inputs.items() if value not in (None, "")}
    for number_ in range(1, limit + 1):
        kept = {}

        def act(screen):
            done, problem = [], "the result was not as expected"
            for place in range(len(route.steps)):
                try:
                    done += follow(screen, route, inputs, steps=[route.steps[place]])
                except Broken as error:
                    problem = f"step {place + 1} no longer works: {error}"
                    break
            task = perform.taught(title, skill, inputs) + (
                "\n\nThis was done in this app before, and the app has changed since. Already done just now: "
                + ("; ".join(f"{s['do']} \"{s['name'][:60]}\"" for s in done) or "nothing") + f". Then {problem}. "
                "Carry on from this screen. A control may have another name now, or sit somewhere else.")
            run = perform.by_model(screen, model, task, given.values())
            kept.update(run=run, steps=done + run.steps, problem=problem)
        result = attempt(act)
        if skill.fingerprint() != expected:
            raise RuntimeError("The expected result was changed during a repair")
        run = kept.get("run")
        tries.append(dict(number=number_, verdict=result.verdict, reasons=result.reasons(), problem=kept.get("problem"),
                          cost=run.cost if run else 0, calls=run.calls if run else 0, said=run.said if run else ""))
        if result.verdict == "match":
            note = dict(problem=kept["problem"], tries=number_)
            return Route(generalise(kept["steps"], inputs), route.profile, expected, [*route.repairs, note]), tries
    return None, tries


def profile_of(route):
    return Profile(**route.profile)


def keep(run, inputs, profile, skill, result):
    """Turn a run into a route. Refused unless the result was a match."""
    if result.verdict != "match":
        raise ValueError(f"Only a match can be kept, and this was {result.verdict}")
    return Route(generalise(run.steps, inputs), asdict(profile), skill.fingerprint())
