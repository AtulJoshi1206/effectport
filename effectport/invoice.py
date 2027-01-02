"""Independent totals for contracts with explicit currency precision and rounding."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
import re

from .core import Action


def _number(value):
    if type(value) not in (str, int, Decimal):
        raise ValueError("Use decimal strings, Decimal or integers")
    try:
        value = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError("Invalid number") from exc
    if (not value.is_finite() or len(value.as_tuple().digits) > 24
            or abs(value.as_tuple().exponent) > 12):
        raise ValueError("Amount outside supported precision")
    return value


def invoice_goal(lines, currency, *, digits=2, rounding="line"):
    """Build an Action from (quantity, unit price in major units) pairs, before tax."""
    if (not isinstance(currency, str) or not re.fullmatch("[A-Z]{3}", currency)
            or type(digits) is not int or not 0 <= digits <= 4
            or rounding not in ("line", "invoice")):
        raise ValueError("Specify a currency, 0–4 minor digits and line or invoice rounding")
    with localcontext() as context:
        context.prec = 110
        total = Decimal(0)
        count = 0
        for count, (quantity, price) in enumerate(lines, 1):
            quantity = _number(quantity)
            if quantity <= 0 or count > 10000:
                raise ValueError("Use positive quantities and at most 10000 lines")
            raw = quantity * _number(price) * (10 ** digits)
            total += raw.to_integral_value(rounding=ROUND_HALF_UP) if rounding == "line" else raw
        if not count:
            raise ValueError("Expected at least one line")
        return Action("invoice totals", {"currency":currency, "item.added":count,
                      "amount":int(total.to_integral_value(rounding=ROUND_HALF_UP))})
