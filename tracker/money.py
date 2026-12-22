"""Money is stored as whole paise (integers), so totals never pick up float errors."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

CURRENCY = "₹"
MAX_PAISE = 10**12  # 1,000 crore rupees


def to_paise(value, allow_zero=False):
    """Turn user input such as '1,250.50' into paise. Raises ValueError if invalid."""
    text = str(value).replace(",", "").replace(CURRENCY, "").strip()
    try:
        amount = Decimal(text)
    except InvalidOperation:
        raise ValueError("Enter the amount as a number, for example 250 or 99.50.") from None
    if not amount.is_finite() or abs(amount) > MAX_PAISE // 100:
        raise ValueError("That amount is too large.")
    paise = int((amount * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    if paise < 0 or (paise == 0 and not allow_zero):
        raise ValueError("The amount must be more than zero.")
    return paise


def fmt(paise):
    """Format paise with Indian digit grouping: 12345600 -> ₹1,23,456."""
    sign = "-" if paise < 0 else ""
    rupees, rest = divmod(abs(paise), 100)
    digits = str(rupees)
    head, tail = digits[:-3], digits[-3:]
    groups = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return f"{sign}{CURRENCY}{','.join(groups + [tail])}" + (f".{rest:02d}" if rest else "")
