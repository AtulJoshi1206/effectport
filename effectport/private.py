"""Keep passwords, keys and card numbers out of recordings.

A hidden value still says whether it changed. Otherwise a password that an action
replaced by mistake would look untouched.
"""
import re

HIDDEN, CHANGED = "[hidden]", "[hidden, changed]"

_NAME = re.compile(
    r"(?<![a-z])(pass(word|wd|phrase|code)?s?|pwd|secrets?|tokens?|api keys?|private keys?|access keys?|credentials?|"
    r"salts?|otp|totp|mfa|pin|cvv|cvc|csc|card numbers?|ibans?|ssn|social security( number)?|session( id)?s?|cookies?|"
    r"csrf|auth(orization)? (code|key|header)s?|(password|pass|key|token) hash(es)?|recovery codes?)(?![a-z])")
_VALUE = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY|\$(2[abxy]|argon2\w*|scrypt|pbkdf2[\w-]*|5|6)\$|\b(pbkdf2|scrypt|argon2)[\w:-]*\$"
    r"|\beyJ[\w-]{8,}\.[\w-]{8,}\.|\b(sk|pk|rk|whsec|ghp|gho|ghs|xox[abp]|glpat)[-_][\w-]{12,}|\bAKIA[0-9A-Z]{16}\b")


def sensitive_name(name):
    """Whether a column or field label names something private. Not fooled by words inside other words."""
    words = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", str(name)).lower()
    return _NAME.search(re.sub(r"[^a-z0-9]+", " ", words)) is not None


def _card(text):
    """A number that passes the check digit every payment card has."""
    for found in re.findall(r"(?<![\d.])\d(?:[ -]?\d){12,18}(?![\d.])", text):
        digits = [int(d) for d in found if d.isdigit()]
        total = sum(d if i % 2 == 0 else sum(divmod(2 * d, 10)) for i, d in enumerate(reversed(digits)))
        if total % 10 == 0 and len(set(digits)) > 1:
            return True
    return False


class Guard:
    """Hides private values by column name, by shape, and by what was typed in a password field."""

    def __init__(self, typed=()):
        # Short text would match by chance and blank out ordinary values.
        self.typed = sorted({text for text in typed if len(text) >= 4}, key=len, reverse=True)

    def private(self, name, value):
        if value in (None, "") or isinstance(value, bool):
            return False
        text = value.decode("utf-8", "replace") if isinstance(value, bytes) else str(value)
        return (sensitive_name(name) or any(secret in text for secret in self.typed)
                or (isinstance(value, (str, bytes)) and (_VALUE.search(text) is not None or _card(text))))

    def row(self, row, old=None, keep=()):
        """A copy of a record. `old` is the record before an edit. Keys and links are kept."""
        if row is None:
            return None
        made = {}
        for name, value in row.items():
            before = (old or {}).get(name)
            if name in keep or not (self.private(name, value) or self.private(name, before)):
                made[name] = value
            elif old is not None and (type(before), before) != (type(value), value):
                made[name] = CHANGED
            else:
                made[name] = HIDDEN if value is not None else None
        return made

    def key(self, key, row):
        """A record's key. Some tables use the secret itself, such as a session id."""
        private = [value for name, value in (row or {}).items() if self.private(name, value)]
        return [HIDDEN if part in private else part for part in key]

    def text(self, text):
        """Labels and row text can repeat what was typed."""
        for secret in self.typed:
            text = text.replace(secret, HIDDEN)
        return HIDDEN if _VALUE.search(text) or _card(text) else text

    def step(self, step):
        made = {name: self.text(value) if isinstance(value, str) else value for name, value in step.items()}
        if step["do"] in ("fill", "select") and (sensitive_name(step.get("name", "")) or made.get("value") != step.get("value")):
            made.pop("value", None)
            made["secret"] = True
        return made
