"""Recognise stored times, so that a routine "last changed" time is not mistaken for an effect."""
import re
from datetime import datetime, timezone


def moment(value):
    """Read a stored time, or None."""
    if isinstance(value, str) and re.match(r"\d{4}-\d\d-\d\d", value):
        try:
            found = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
        return found if found.tzinfo else found.replace(tzinfo=timezone.utc)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        for scale in (1, 1000, 1000000):
            if 1e9 < value / scale < 4e9:
                return datetime.fromtimestamp(value / scale, timezone.utc)
    return None


def clock(before, after, column=""):
    """Whether a change only moves a "last changed" time forward.

    The column must be named for it. Any other time that moves, such as a due date,
    carries meaning. So does a time that appears where there was none, such as a
    deletion date, unless the column is named for edits.
    """
    if not re.search(r"updat|modif|edit|(^|_)last_|changed", column, re.I):
        return False
    old, new = moment(before), moment(after)
    return new is not None and (before is None or (old is not None and new >= old))
