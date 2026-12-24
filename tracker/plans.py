"""Planned payments: spreads a big cost, such as a college fee, over the months before it."""
from datetime import date, timedelta
from statistics import median

from .money import to_paise
from .recurring import next_after
from .store import (CATEGORIES, NotFound, check_date, check_month, clean_transaction, months_between,
                    shift_month)

EVERY = (0, 3, 6, 12)      # months between payments; 0 means once
BIG = 500000               # suggest a plan only for payments of ₹5,000 or more
MATCH_DAYS = 60            # how far from the due date to look for the payment


def _add_months(day, count):
    for _ in range(count):
        day = next_after(day, day, "monthly")
    return day


def list_plans(store, today=None):
    """Each plan with its open period, or its last one if everything is paid."""
    today = today or date.today()
    month = today.isoformat()[:7]
    with store.connect() as db:
        plans = [dict(row) for row in db.execute("SELECT * FROM plans")]
        periods = [dict(row) for row in db.execute("SELECT * FROM plan_periods ORDER BY due_date, id")]
        spent = [dict(row) for row in db.execute(
            "SELECT * FROM transactions WHERE type = 'expense' AND id NOT IN"
            " (SELECT transaction_id FROM plan_periods WHERE transaction_id IS NOT NULL)"
            " ORDER BY date DESC")]
    result = []
    for plan in plans:
        own = [p for p in periods if p["plan_id"] == plan["id"]]
        if not own:  # its only payment was deleted
            continue
        now = next((p for p in own if p["transaction_id"] is None), own[-1])
        due = date.fromisoformat(now["due_date"])
        count = months_between(now["start_month"], now["due_date"][:7])
        done = min(max(months_between(now["start_month"], month), 0), count)
        share = now["amount_paise"] // count
        near = [(due + timedelta(days=d)).isoformat() for d in (-MATCH_DAYS, MATCH_DAYS)]
        result.append({**plan, "amount_paise": now["amount_paise"], "due_date": now["due_date"],
                       "start_month": now["start_month"], "paid": now["transaction_id"] is not None,
                       "monthly": share, "overdue": now["transaction_id"] is None and due < today,
                       "set_aside": now["amount_paise"] if done == count else share * done,
                       "matches": [] if now["transaction_id"] else [
                           t for t in spent if near[0] <= t["date"] <= near[1]
                           and t["category"] == plan["category"]
                           and t["amount_paise"] * 2 >= now["amount_paise"]][:5]})
    return sorted(result, key=lambda p: (p["paid"], p["due_date"]))


def get_plan(store, plan_id, today=None):
    for plan in list_plans(store, today):
        if plan["id"] == plan_id:
            return plan
    raise NotFound(f"There is no planned payment with ID {plan_id}.")


def add_plan(store, data, today=None):
    today = today or date.today()
    name = " ".join(str(data.get("name") or "").split())
    if not 1 <= len(name) <= 60:
        raise ValueError("Give the payment a name of up to 60 characters.")
    amount, due = to_paise(data.get("amount")), check_date(data.get("due_date"))
    if data.get("category") not in CATEGORIES["expense"]:
        raise ValueError("Choose a category.")
    if data.get("every_months", 0) not in EVERY:
        raise ValueError("Repeat must be never, or every 3, 6 or 12 months.")
    start = check_month(data.get("start_month") or today.isoformat()[:7])
    if due < today.isoformat():
        raise ValueError("Choose a due date from today onwards.")
    if not start <= due[:7] or months_between(start, due[:7]) > 60:
        raise ValueError("Start saving before the due date, at most five years ahead.")
    with store.connect() as db:
        plan_id = db.execute("INSERT INTO plans (name, category, every_months) VALUES (?, ?, ?)",
                             (name, data["category"], data.get("every_months", 0))).lastrowid
        db.execute("INSERT INTO plan_periods (plan_id, start_month, due_date, amount_paise)"
                   " VALUES (?, ?, ?, ?)", (plan_id, start, due, amount))
    return get_plan(store, plan_id, today)


def mark_paid(store, plan_id, transaction_id=None, amount=None, day=None, today=None):
    """Link the payment, or record a new one, then open the next period if the plan repeats."""
    today = today or date.today()
    plan = get_plan(store, plan_id, today)
    if plan["paid"]:
        raise ValueError("This payment is already marked as paid.")
    if transaction_id:
        paid = store.get(transaction_id)
        if paid["type"] != "expense" or transaction_id in store.planned_ids():
            raise ValueError("Choose an expense that is not linked to another plan.")
    new = None if transaction_id else clean_transaction({
        "type": "expense", "amount": amount, "category": plan["category"], "note": plan["name"],
        "date": day or today.isoformat()})
    with store.connect() as db:
        if new:
            transaction_id = db.execute(
                "INSERT INTO transactions (type, amount_paise, category, note, date, person)"
                " VALUES (?, ?, ?, ?, ?, ?)", new).lastrowid
            paid = {"amount_paise": new[1], "date": new[4]}
        month = paid["date"][:7]
        db.execute("UPDATE plan_periods SET transaction_id = ?, amount_paise = ?, due_date = ?,"
                   " start_month = MIN(start_month, ?) WHERE plan_id = ? AND transaction_id IS NULL",
                   (transaction_id, paid["amount_paise"], paid["date"], month, plan_id))
        if plan["every_months"]:
            due = _add_months(date.fromisoformat(plan["due_date"]), plan["every_months"])
            while due.isoformat()[:7] <= month:
                due = _add_months(due, plan["every_months"])
            db.execute("INSERT INTO plan_periods (plan_id, start_month, due_date, amount_paise)"
                       " VALUES (?, ?, ?, ?)",
                       (plan_id, shift_month(month, 1), due.isoformat(), paid["amount_paise"]))
    return get_plan(store, plan_id, today)


def delete_plan(store, plan_id):
    """Remove a plan. Payments it was linked to are kept and count in full again."""
    plan = get_plan(store, plan_id)
    with store.connect() as db:
        db.execute("DELETE FROM plans WHERE id = ?", (plan_id,))
    return plan


def suggest(store, today=None):
    """Big payments to the same payee at a steady gap of about 3, 6 or 12 months."""
    today = today or date.today()
    with store.connect() as db:
        rows = [dict(row) for row in db.execute(
            "SELECT * FROM transactions WHERE type = 'expense' AND amount_paise >= ? AND note != ''"
            " AND recurring_id IS NULL ORDER BY date", (BIG,))]
        planned = {row["name"].casefold() for row in db.execute("SELECT name FROM plans")}
    groups = {}
    for row in rows:
        groups.setdefault((row["note"].casefold(), row["category"]), []).append(row)
    found = []
    for (name, category), paid in groups.items():
        largest = max(p["amount_paise"] for p in paid)
        paid = [p for p in paid if p["amount_paise"] >= largest * 0.75]
        days = [date.fromisoformat(p["date"]) for p in paid]
        gaps = [(b - a).days for a, b in zip(days, days[1:])]
        if name in planned or not gaps:
            continue
        usual = median(gaps)
        every = min(EVERY[1:], key=lambda m: abs(m * 30.44 - usual))
        due = _add_months(days[-1], every)
        if all(abs(gap - every * 30.44) <= 25 for gap in gaps) and due >= today:
            found.append({"name": paid[-1]["note"], "category": category, "every_months": every,
                          "amount_paise": paid[-1]["amount_paise"], "due_date": due.isoformat(),
                          "count": len(paid)})
    return sorted(found, key=lambda s: s["due_date"])
