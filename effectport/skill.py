"""Turn one recording into a skill that can be used with other values."""
import json
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path


@dataclass
class Skill:
    """What to do, with the values that vary taken out and named."""
    steps: list
    inputs: dict = field(default_factory=dict)

    def to_dict(self):
        return {"inputs": self.inputs, "steps": self.steps}

    def save(self, path):
        Path(path).write_text(json.dumps(self.to_dict(), indent=1) + "\n", encoding="utf-8")

    def describe(self):
        """The steps in words, with inputs in braces."""
        return "\n".join(f"{number}. {words(step)}" for number, step in enumerate(self.steps, 1))


def words(step):
    text = f"{step['do']} {step.get('role', '')} \"{step.get('name', '')}\"".replace("  ", " ")
    if step["do"] == "press":
        text = f"press {step['key']} in {step.get('role', '')} \"{step.get('name', '')}\""
    if step.get("value"):
        text += f" with {step['value']}"
    if step.get("row"):
        text += " in the row showing " + ", ".join(step["row"])
    if step.get("dialog"):
        text += f" in the dialog \"{step['dialog']}\""
    if step.get("accept"):
        text += " and accept the browser's question"
    return text


def number(value):
    """Read a number the way a person writes one, or None."""
    if isinstance(value, bool) or value is None or isinstance(value, bytes):
        return None
    text = re.sub(r"[\s$€£,]", "", str(value))
    try:
        found = Decimal(text)
    except InvalidOperation:
        return None
    return found if found.is_finite() else None


def same(typed, stored, scale=1):
    """Whether a stored value is what was typed, allowing for money kept in cents."""
    if typed is None or stored is None:
        return False
    if str(typed).strip() == str(stored).strip():
        return True
    left, right = number(typed), number(stored)
    return left is not None and right is not None and left * scale == right


def _facts(recording):
    """Values of the records the task touched, those it was given first."""
    for change in recording.changes:
        for column, value in (change["after"] or {}).items():
            if change["op"] == "add" or value != (change["before"] or {}).get(column):
                yield f"{change['table']}.{column}", value, "set"
    for change in recording.changes:
        for column, value in (change["before"] or {}).items():
            yield f"{change['table']}.{column}", value, "find"
    for near in recording.related:
        for column, value in near["row"].items():
            yield f"{near['table']}.{column}", value, "find"


def _alike(label, name):
    """How many words a label and a column share."""
    split = lambda text: set(re.findall(r"[a-z]+", text.lower()))  # noqa: E731
    return len(split(label) & split(name.split(".")[1]))


def _shown(value, text):
    """Whether a click showed this value. Short values would match by chance."""
    if isinstance(value, str) and number(value) is None:
        return (len(value.strip()) >= 4 and not _clock(value)
                and re.search(rf"(?<!\w){re.escape(value.strip())}(?!\w)", text) is not None)
    # Amounts count only when written as money, such as $1,250.00.
    amounts = [number(found) for found in re.findall(r"[$€£]\s?\d[\d,]*\.\d\d(?!\d)", text)]
    return any(same(amount, value) or same(amount, value, 100) for amount in amounts)


def _clock(value):
    return isinstance(value, str) and re.match(r"\d{4}-\d\d-\d\d", value) is not None


def learn(recording):
    """Name each typed value and each chosen record after the data it belongs to.

    A value is named by the column that holds it, or by its label on the screen
    if no changed record holds it. Values themselves stay only as examples.
    """
    facts = list(_facts(recording))
    inputs, known = {}, []

    def name_of(value, label):
        for name, text in known:
            if text == value:
                return name
        found = [(name, use) for name, stored, use in facts if same(value, stored) or same(value, stored, 100)]
        found.sort(key=lambda item: -_alike(label, item[0]))
        name, use = found[0] if found else (label, "find")
        number_ = 2
        while name in inputs:
            name, number_ = f"{name} {number_}", number_ + 1
        inputs[name] = {"label": label, "example": value, "use": use}
        known.append((name, value))
        return name

    steps = []
    for step in recording.steps:
        made = {key: step[key] for key in ("do", "role", "name", "key", "accept") if key in step}
        if "value" in step:
            made["value"] = "{" + name_of(step["value"], step.get("name", "")) + "}"
        elif step.get("secret"):
            made["value"] = "{password}"
        place = step.get("in", "")
        row = re.match(r'row "(.*?)"(?: in |$)', place)
        dialog = re.search(r'dialog "(.*?)"$', place)
        if dialog:
            made["dialog"] = dialog[1]
        if step["do"] in ("click", "press"):
            # A chosen record shows up as its own values in what was clicked.
            for name, value, use in facts:
                if use != "find" or value in (None, 0):
                    continue
                if _shown(value, step.get("name", "")) or (row and _shown(value, row[1])):
                    name_of(value, name.split(".")[1].replace("_", " "))
            for name, value in sorted(known, key=lambda item: -len(str(item[1]))):
                if "{" + name + "}" in made["name"] or not isinstance(value, str) or len(value.strip()) < 4:
                    continue
                made["name"] = re.sub(rf"(?<!\w){re.escape(value)}(?!\w)", lambda _: "{" + name + "}", made["name"])
            if row:
                shown = ["{" + name + "}" for name, value in known if _shown(value, row[1])]
                if shown:
                    made["row"] = shown
        steps.append(made)
    return Skill(steps, inputs)
