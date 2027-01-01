"""Combine a SQLite observation with an isolated SMTP sink's message count."""
from .observe import observe


def _count(reader):
    if reader is None:
        return None
    try:
        value = reader()
    except (OSError, TimeoutError):
        return None
    return value if type(value) is int and value >= 0 else None


def observe_with_mail(db, action, *, count=None, ignore=()):
    """Missing, unavailable or reset counters cannot establish zero delivery."""
    before = _count(count)
    effects = observe(db, action, ignore=ignore)
    after = _count(count)
    if "smtp.added" in effects:
        raise ValueError("Table name smtp conflicts with SMTP evidence")
    effects["smtp.added"] = (
        after - before if before is not None and after is not None and after >= before
        else None
    )
    return effects
