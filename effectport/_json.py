"""Reject ambiguous JSON before evaluating evidence or running an action."""
import json


def _object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return obj


def _invalid(_):
    raise ValueError("Non-finite JSON number")


def loads(text):
    try:
        return json.loads(text, object_pairs_hook=_object, parse_constant=_invalid)
    except RecursionError as exc:
        raise ValueError("JSON nested too deeply") from exc
