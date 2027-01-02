"""Portable contracts from reviewed OpenAdapt Flow steps and observed effects."""
from dataclasses import dataclass
from .core import Action


@dataclass(frozen=True)
class Skill:
    intents: tuple[str, ...]
    goal: Action

    def to_dict(self):
        return {"intents": list(self.intents), "goal": self.goal.to_dict()}


def learn(workflow, before, after, *, mail_count):
    """Learn a single reversible deletion from canonical before/after records."""
    if not workflow.get("steps") or type(mail_count) is not int or mail_count != 0:
        raise ValueError("Need recorded steps and verified zero mail")
    intents = []
    for step in workflow["steps"]:
        if step.get("action") not in ("click", "wait", "scroll") or step.get("secret"):
            raise ValueError("Only reviewed click, scroll and wait steps supported")
        if step["action"] == "click":
            intent = step.get("intent")
            if not isinstance(intent, str) or not intent.strip():
                raise ValueError("Missing step intent")
            intents.append(intent)
    if not intents or before.get("status") != "draft" or before.get("deleted") is not None:
        raise ValueError("Need a demonstrated active draft")
    if not after.get("deleted") or not before.get("items") or "deleted" not in before:
        raise ValueError("No retained draft and items")
    for key in ("id", "number", "status", "currency", "amount", "items"):
        if (key not in before or key not in after or before[key] is None
                or type(before[key]) is not type(after[key]) or before[key] != after[key]):
            raise ValueError(f"Unverified preservation of {key}")
    return Skill(tuple(intents), Action("delete draft", {
        "invoice.removed": 1, "invoice.added": 1, "smtp.added": mail_count,
        "retained": True, "trashed": True,
    }))
