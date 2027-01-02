"""Carry out a task on an app's screen: by a model, or by matching names without one.

Whoever acts here never decides whether the task worked. That is `verify`, which
reads the database and the mail count and is told nothing about what was claimed.
"""
import json
from dataclasses import dataclass, field
from time import monotonic

from .automatic import _words
from .claude import ModelError, answer
from .screen import StepError
from .skill import number, shown

SYSTEM = """You use a web app for someone by choosing elements on its screen. The data is made up.
Reply with one JSON object and nothing else:
{"why": "<a few words>", "steps": [...], "done": true or false, "stuck": "<reason, only if the task cannot be done here>"}
Each step is one of:
{"do": "click", "ref": <number>}
{"do": "fill", "ref": <number>, "value": "<text>"}
{"do": "select", "ref": <number>, "value": "<one of its options>"}
{"do": "press", "ref": <number>, "key": "Enter" | "Escape" | "ArrowDown" | "ArrowUp" | "Tab"}
Rules:
- Give all steps that can be done on the screen as shown, at most 8. A click must be the last one.
- Type only the values you were given. If the app insists on a field you have no value for, reuse the given value that fits best.
- Do exactly what was asked and nothing more. Never send, publish, pay or issue anything unless asked.
- Work on exactly the record that was described. If several look alike, open them to tell them apart.
- If the browser asked a question and it was refused, repeat the click with "accept": true only if that question is part of the task.
- Say done only when the screen shows that it worked. Give no steps with it."""


@dataclass
class Run:
    """What was done, and what it took. `said` is the actor's own claim and proves nothing."""
    steps: list = field(default_factory=list)
    failed: list = field(default_factory=list)  # Steps that could not be carried out.
    said: str = "stopped"
    why: str = ""
    calls: int = 0
    cost: float = 0.0
    tokens: int = 0
    seconds: float = 0.0
    invented: list = field(default_factory=list)  # Typed values nobody gave.

    def paid(self, replies):
        self.calls += len(replies)
        self.cost += sum(reply.cost for reply in replies)
        self.tokens += sum(reply.tokens for reply in replies)


def request(title, skill, inputs):
    """The task as someone would ask for it, without what the skill knows."""
    lines = [f"Task: {title}"]
    for use, intro in (("find", "The record to work on:"), ("set", "Values to use:")):
        given = [f"- {skill.inputs[name]['label']}: {value}" for name, value in inputs.items()
                 if value not in (None, "") and skill.inputs[name]["use"] == use]
        lines += [intro, *given] if given else []
    return "\n".join(lines)


def taught(title, skill, inputs):
    """The same request with what was learned from the demonstration."""
    given = {name: value for name, value in inputs.items() if value not in (None, "")}
    return "\n".join([
        request(title, skill, inputs), "",
        "Someone showed this task once in another app. Their steps, with values in braces:", skill.describe(), "",
        "What it led to there:", skill.outcome(), "",
        "The values in braces are: " + "; ".join(f"{name} = {value}" for name, value in given.items()) + ".",
        "This app has other names and another layout, and may need other steps. The result must be the same kind of result."])


def _steps(data):
    steps = data.get("steps") or []
    if not isinstance(steps, list) or len(steps) > 8:
        raise ValueError("give a list of at most 8 steps")
    for step in steps:
        if step.get("do") not in ("click", "fill", "select", "press"):
            raise ValueError(f"there is no step {step.get('do')!r}")
        if not isinstance(step.get("ref"), int) and step["do"] != "press":
            raise ValueError("each step needs the number of an element")
        if step["do"] in ("fill", "select") and not isinstance(step.get("value"), (str, int, float)):
            raise ValueError(f"{step['do']} needs a value")
    if not steps and not data.get("done") and not data.get("stuck"):
        raise ValueError("give steps, or say done or stuck")
    return dict(data, steps=steps)


def by_model(screen, model, task, values, *, turns=20):
    """Let a model do a task, one screen at a time. It sees the screen as text and nothing else."""
    run, start, past, note = Run(), monotonic(), [], ""
    known = [str(value) for value in values if value not in (None, "")]
    for _ in range(turns):
        seen = screen.look()
        prompt = "\n\n".join(filter(None, [
            task, "Done so far:\n" + "\n".join(past[-12:]) if past else "", note, "Screen now:\n" + screen.text(seen)]))
        try:
            data, replies = answer(model, SYSTEM, prompt, _steps)
        except ModelError as error:
            run.said, run.why = "failed", str(error)
            break
        run.paid(replies)
        run.why = str(data.get("stuck") or data.get("why") or "")[:200]
        if data.get("stuck") or data.get("done"):
            run.said = "stuck" if data.get("stuck") else "done"
            break
        note = ""
        for step in data["steps"]:
            value = str(step.get("value", ""))
            try:
                used = screen.do(step["do"], step.get("ref"), value=value, key=str(step.get("key", "")),
                                 accept=step.get("accept") is True)
            except StepError as error:
                run.failed.append(dict(step, error=str(error)))
                note = f"The step {json.dumps(step)} did not work: {error}"
                break
            run.steps.append(used)
            past.append(f"- {used['do']} {used['role']} \"{used['name'][:80]}\"" + (f" with \"{value}\"" if value else ""))
            if used["do"] == "fill" and value and not any(value == other or (
                    number(value) is not None and number(value) == number(other)) for other in known):
                run.invented.append({"name": used["name"], "value": value})
            if screen.asked:
                note = f"The browser asked: {screen.asked!r}. It was {'accepted' if step.get('accept') else 'refused'}."
            if used["do"] in ("click", "press"):
                break  # Anything may have changed, so look again before the next step.
    run.seconds = monotonic() - start
    return run


CLICKS = {"link", "button", "menuitem", "tab", "item", "option"}
FIELDS = {"textbox", "searchbox", "spinbutton", "combobox"}


def by_names(screen, skill, inputs):
    """Follow the demonstrated steps by matching their names to what is on screen. No model is used."""
    run, start = Run(), monotonic()
    given = {name: str(value) for name, value in inputs.items() if value not in (None, "")}

    def filled(text):
        for name, value in given.items():
            text = text.replace("{" + name + "}", value)
        return text
    for step in skill.steps:
        screen.look()
        seen = screen._call("() => window.__effectport.refs.map(window.__effectport.describe)")
        name, value = filled(step.get("name", "")), filled(step.get("value", ""))
        rows = [filled(part) for part in step.get("row", []) if "{" not in filled(part)]
        if "{" in value:
            continue  # A value that was not given, such as the number the other app used.
        roles = FIELDS if step["do"] in ("fill", "select", "press") else CLICKS
        scored = []
        for ref, item in enumerate(seen, 1):
            if item["role"] not in roles or item.get("disabled"):
                continue
            if rows:
                text = f"{item['name']} {item['in']}"
                score = sum(part in text or shown(part, text) for part in rows) / len(rows)
                score = score if score == 1 else 0
            else:
                wanted, words = _words(name), _words(item["name"])
                score = len(wanted & words) / len(wanted | words) if wanted | words else 0
                score += item["name"].casefold() == name.casefold()
            if score > 0:
                scored.append((score, -ref, ref))
        scored.sort(reverse=True)
        if not scored or scored[0][0] < 0.5 or (not rows and len(scored) > 1 and scored[0][0] == scored[1][0]
                                                and seen[scored[0][2] - 1]["name"] != seen[scored[1][2] - 1]["name"]):
            run.failed.append(dict(step, error="Nothing on screen has a matching name"))
            run.why = f"no match for {name!r}"
            break
        ref = scored[0][2]
        do = step["do"]
        if do in ("fill", "select"):
            do = "select" if seen[ref - 1].get("options") else "fill"
        try:
            run.steps.append(screen.do(do, ref, value=value, key=step.get("key", ""), accept=bool(step.get("accept"))))
        except StepError as error:
            run.failed.append(dict(step, error=str(error)))
            run.why = str(error)
            break
    else:
        run.said = "done"
    run.seconds = monotonic() - start
    return run
