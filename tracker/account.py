"""The bank balance: worked out from an opening balance and every entry since."""
from calendar import monthrange
from datetime import date, timedelta

from .money import fmt, to_paise
from .recurring import upcoming
from .store import SIGNED, check_date, check_month

LOW = 100000  # warn below ₹1,000 unless the user picks another amount
KEYS = ("opening", "checked_date", "checked_balance", "low")


def _settings(store):
    with store.connect() as db:
        rows = db.execute("SELECT key, value FROM settings").fetchall()
    return {row["key"]: row["value"] for row in rows if row["key"] in KEYS}


def _save(store, **values):
    with store.connect() as db:
        db.executemany("INSERT OR REPLACE INTO settings VALUES (?, ?)",
                       [(key, str(value)) for key, value in values.items()])


def _moved(store, until):
    """Everything that came in, less everything that went out, up to a date."""
    with store.connect() as db:
        return db.execute(f"SELECT COALESCE(SUM({SIGNED}), 0) FROM transactions WHERE date <= ?",
                          (until,)).fetchone()[0]


def _anchor(store, balance, day):
    _save(store, opening=balance - _moved(store, day), checked_date=day, checked_balance=balance)


def set_balance(store, amount, low=None, today=None):
    """Record what the bank shows today."""
    text = str(amount).strip()
    paise = to_paise(text.lstrip("-"), allow_zero=True) * (-1 if text.startswith("-") else 1)
    if low not in (None, ""):
        _save(store, low=to_paise(low, allow_zero=True))
    _anchor(store, paise, (today or date.today()).isoformat())


def use_statement(store, closing, day):
    """Match a bank statement after importing it. The newest known balance always wins."""
    saved = _settings(store)
    if "checked_date" in saved and saved["checked_date"] > check_date(day):
        closing, day = int(saved["checked_balance"]), saved["checked_date"]
    _anchor(store, closing, day)


def status(store, month, today=None):
    """Balance at the end of a month (or today) and the lowest it reached. None if not set up."""
    today = today or date.today()
    check_month(month)
    saved = _settings(store)
    if "opening" not in saved or month > today.isoformat()[:7]:
        return None
    last = min(f"{month}-{monthrange(*map(int, month.split('-')))[1]}", today.isoformat())
    before = (date.fromisoformat(f"{month}-01") - timedelta(days=1)).isoformat()
    balance = int(saved["opening"]) + _moved(store, before)
    lowest, lowest_date = balance, f"{month}-01"
    with store.connect() as db:
        for row in db.execute(f"SELECT date, SUM({SIGNED}) AS moved FROM transactions"
                              " WHERE date > ? AND date <= ? GROUP BY date ORDER BY date", (before, last)):
            balance += row["moved"]
            if balance < lowest:
                lowest, lowest_date = balance, row["date"]
    return {"balance": balance, "date": last, "lowest": lowest, "lowest_date": lowest_date,
            "low": int(saved.get("low", LOW)), "checked_date": saved["checked_date"]}


def expected_low(store, balance, today):
    """The lowest point in the next 31 days if only known payments happen."""
    until = (today + timedelta(days=31)).isoformat()
    items = [(i["date"], i["amount_paise"] * (1 if i["type"] == "income" else -1))
             for i in upcoming(store, until)]
    with store.connect() as db:
        items += [(max(row["due_date"], today.isoformat()), -row["amount_paise"]) for row in db.execute(
            "SELECT * FROM plan_periods WHERE transaction_id IS NULL AND due_date <= ?", (until,))]
    lowest, day = balance, None
    for when, paise in sorted(items):
        balance += paise
        if balance < lowest:
            lowest, day = balance, when
    return lowest, day


def warnings(store, month, today):
    now = status(store, month, today)
    if not now:
        return
    def nice(day):
        return f"{int(day[8:])} {date.fromisoformat(day):%B}"
    current = month == today.isoformat()[:7]
    if current and now["balance"] < now["low"]:
        yield "over", f"Your bank balance is low: {fmt(now['balance'])}", \
            f"You asked to be warned below {fmt(now['low'])}."
    elif now["lowest"] < now["low"]:
        yield "info", f"Your balance fell to {fmt(now['lowest'])} on {nice(now['lowest_date'])}", \
            f"That is below your warning level of {fmt(now['low'])}."
    if current and now["balance"] >= now["low"]:
        lowest, day = expected_low(store, now["balance"], today)
        if day and lowest < now["low"]:
            yield "warning", f"Your balance could drop to {fmt(lowest)} by {nice(day)}", \
                "This counts the recurring and planned payments due in the next month."
