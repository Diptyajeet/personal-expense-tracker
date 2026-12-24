"""Recurring income and expenses, such as rent, salary and subscriptions."""
from calendar import monthrange
from datetime import date, timedelta

from .store import NotFound, clean_transaction

FREQUENCIES = ("weekly", "monthly", "yearly")


def next_after(day, start, frequency):
    """The next date in the series. A series started on the 31st returns to the 31st."""
    if frequency == "weekly":
        return day + timedelta(days=7)
    index = day.year * 12 + day.month - 1 + (1 if frequency == "monthly" else 12)
    year, month = index // 12, index % 12 + 1
    return date(year, month, min(start.day, monthrange(year, month)[1]))


def _dates(rule, until):
    """Dates still to be recorded, up to and including `until`."""
    day, start = date.fromisoformat(rule["next_date"]), date.fromisoformat(rule["start_date"])
    while day.isoformat() <= until:
        yield day
        day = next_after(day, start, rule["frequency"])


def list_rules(store):
    with store.connect() as db:
        return [dict(row) for row in
                db.execute("SELECT * FROM recurring ORDER BY active DESC, next_date, id")]


def add_rule(store, data, today=None):
    today = today or date.today()
    kind, amount, category, note, start, _ = clean_transaction(data)
    if kind not in ("income", "expense"):
        raise ValueError("Only income and expenses can repeat.")
    if data.get("frequency") not in FREQUENCIES:
        raise ValueError("Repeat must be weekly, monthly or yearly.")
    if start < (today - timedelta(days=366)).isoformat():
        raise ValueError("The first date can be at most one year ago.")
    with store.connect() as db:
        new_id = db.execute(
            "INSERT INTO recurring (type, amount_paise, category, note, frequency, start_date,"
            " next_date) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (kind, amount, category, note, data["frequency"], start, start)).lastrowid
    post_due(store, today)
    return get_rule(store, new_id)


def get_rule(store, rule_id):
    with store.connect() as db:
        row = db.execute("SELECT * FROM recurring WHERE id = ?", (rule_id,)).fetchone()
    if row is None:
        raise NotFound(f"There is no recurring payment with ID {rule_id}.")
    return dict(row)


def set_active(store, rule_id, active, today=None):
    """Pause or resume. Dates that passed while it was paused are skipped."""
    today = today or date.today()
    rule = get_rule(store, rule_id)
    next_date = rule["next_date"]
    if active and not rule["active"]:
        missed = list(_dates(rule, (today - timedelta(days=1)).isoformat()))
        if missed:
            start = date.fromisoformat(rule["start_date"])
            next_date = next_after(missed[-1], start, rule["frequency"]).isoformat()
    with store.connect() as db:
        db.execute("UPDATE recurring SET active = ?, next_date = ? WHERE id = ?",
                   (int(active), next_date, rule_id))
    post_due(store, today)
    return get_rule(store, rule_id)


def delete_rule(store, rule_id):
    """Stop a recurring payment. Transactions it already recorded are kept."""
    rule = get_rule(store, rule_id)
    with store.connect() as db:
        db.execute("DELETE FROM recurring WHERE id = ?", (rule_id,))
    return rule


def post_due(store, today=None):
    """Record every payment that has come due. Safe to call at any time."""
    today = (today or date.today()).isoformat()
    count = 0
    with store.connect() as db:
        if not db.execute("SELECT 1 FROM recurring WHERE active = 1 AND next_date <= ?",
                          (today,)).fetchone():
            return 0
        db.execute("BEGIN IMMEDIATE")  # the console and web app may both run this
        for row in db.execute("SELECT * FROM recurring WHERE active = 1 AND next_date <= ?",
                              (today,)).fetchall():
            for day in _dates(row, today):
                db.execute("INSERT INTO transactions (type, amount_paise, category, note, date,"
                           " recurring_id) VALUES (?, ?, ?, ?, ?, ?)",
                           (row["type"], row["amount_paise"], row["category"], row["note"],
                            day.isoformat(), row["id"]))
                count += 1
            start = date.fromisoformat(row["start_date"])
            db.execute("UPDATE recurring SET next_date = ? WHERE id = ?",
                       (next_after(day, start, row["frequency"]).isoformat(), row["id"]))
    return count


def upcoming(store, until):
    """Payments expected up to and including a date, soonest first."""
    items = [{**{k: rule[k] for k in ("id", "type", "amount_paise", "category", "note")},
              "date": day.isoformat()}
             for rule in list_rules(store) if rule["active"] for day in _dates(rule, until)]
    return sorted(items, key=lambda item: item["date"])
