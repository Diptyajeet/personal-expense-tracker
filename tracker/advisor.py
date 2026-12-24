"""Budget Advisor: compares a month's spending with the budget and explains what to do."""
from calendar import monthrange
from datetime import date
from statistics import median

from . import account
from .money import fmt
from .recurring import upcoming
from .store import CATEGORIES, OVERALL, check_month, shift_month

WARN_AT = 80            # percent of a budget that triggers a warning
MIN_DAYS_FOR_PACE = 7   # too early in the month, a forecast is only noise
FIXED = ("Rent", "Bills")  # paid once: no "nearly used" warning, no daily pace
JUMP = 1.25             # flag a category this much above last month


def _line(name, spent, limit):
    if not limit:
        status = "none"
    elif spent > limit:
        status = "over"
    elif spent * 100 >= limit * WARN_AT and name not in FIXED:
        status = "warning"
    else:
        status = "ok"
    return {"category": name, "spent": spent, "limit": limit, "remaining": limit - spent,
            "percent": round(spent * 100 / limit) if limit else None, "status": status}


def unusual(store, month):
    """Payments over three times the category's median in the six months before."""
    history, planned = {}, store.planned_ids()
    for i in range(1, 7):
        for t in store.list(shift_month(month, -i)):
            if t["type"] == "expense":
                history.setdefault(t["category"], []).append(t["amount_paise"])
    found = []
    for t in store.list(month):
        past = history.get(t["category"], [])
        if t["type"] == "expense" and t["id"] not in planned and len(past) >= 4:
            usual = int(median(past))
            if t["amount_paise"] > usual * 3 and t["amount_paise"] - usual > 50000:
                found.append({**t, "usual": usual})
    return sorted(found, key=lambda t: t["usual"] - t["amount_paise"])


def advise(store, month, today=None):
    today = today or date.today()
    check_month(month)
    days = monthrange(*map(int, month.split("-")))[1]
    current = month == today.isoformat()[:7]
    spent = store.budget_spending(month)
    set_aside = store.set_aside(month)
    planned = store.planned_ids()
    limits = store.budgets(month)

    overall = _line(OVERALL, sum(spent.values()), limits.get(OVERALL, 0))
    lines = [_line(c, spent.get(c, 0), limits.get(c, 0)) for c in CATEGORIES["expense"]]
    lines = sorted((l for l in lines if l["spent"] or l["limit"]),
                   key=lambda l: -l["spent"])
    alerts = []

    def alert(level, title, detail):
        alerts.append({"level": level, "title": title, "detail": detail})

    # 1. Budget limits
    for line in [overall, *lines]:
        name = "Overall" if line is overall else line["category"]
        if line["status"] == "over":
            alert("over", f"{name} budget exceeded by {fmt(-line['remaining'])}",
                  f"You spent {fmt(line['spent'])} against a budget of {fmt(line['limit'])}.")
        elif line["status"] == "warning":
            alert("warning", f"{name} budget is {line['percent']}% used",
                  f"{fmt(line['remaining'])} is left of {fmt(line['limit'])}.")

    # 2. Pace: where will the month end if spending continues like this?
    projected = daily = None
    due = 0
    if current:
        due = sum(item["amount_paise"] for item in upcoming(store, f"{month}-{days}")
                  if item["type"] == "expense")
    if current and overall["limit"]:
        days_left = days - today.day + 1  # today still counts
        daily = max(overall["remaining"] - due, 0) // days_left
        if today.day >= MIN_DAYS_FOR_PACE:
            so_far = [(t, t["amount_paise"] * (1 if t["type"] == "expense" else -1))
                      for t in store.list(month) if t["type"] in ("expense", "refund")
                      and t["date"] <= today.isoformat() and t["id"] not in planned]
            everyday = max(0, sum(paise for t, paise in so_far
                                  if t["category"] not in FIXED and not t["recurring_id"]))
            expected = sum(paise for _, paise in so_far) \
                + sum(share["amount_paise"] for share in set_aside) + everyday * (days - today.day) // today.day + due
            projected = max(expected, overall["spent"])
            if projected > overall["limit"] and overall["status"] != "over":
                alert("warning", f"On pace to finish {fmt((projected - overall['limit']) // 100 * 100)} over budget",
                      f"Keep spending under {fmt(daily // 100 * 100)} a day to stay within it."
                      if daily >= 100 else "Upcoming payments already use what is left.")

    # 3. Spending more than you earn
    totals = store.totals(month)
    if totals["income"] and totals["balance"] < 0:
        alert("over", f"You spent {fmt(-totals['balance'])} more than you earned",
              f"Income was {fmt(totals['income'])} and expenses were {fmt(totals['expense'])}.")

    # 4. The two biggest jumps on last month
    previous = store.budget_spending(shift_month(month, -1))
    jumps = [(l["spent"] - previous[l["category"]], l) for l in lines
             if previous.get(l["category"], 0) > 0 and l["spent"] > previous[l["category"]] * JUMP]
    for rise, line in sorted(jumps, key=lambda j: -j[0])[:2]:
        alert("info", f"{line['category']} is up {fmt(rise)} on last month",
              f"{fmt(line['spent'])} this month, {fmt(line['spent'] - rise)} last month.")

    # 5. The most unusual payment, compared with the usual size in its category
    for payment in unusual(store, month)[:1]:
        name = payment["note"] or payment["category"]
        alert("info", f"Unusually large: {name}, {fmt(payment['amount_paise'])}",
              f"A typical {payment['category']} payment is {fmt(payment['usual'] // 100 * 100)}.")

    # 6. Bank balance
    for level, title, detail in account.warnings(store, month, today):
        alert(level, title, detail)

    if not limits:
        alert("info", "No budget set for this month",
              "Set an overall or category budget to get spending alerts.")
    elif not any(a["level"] in ("over", "warning") for a in alerts):
        alert("ok", "You are within budget", "No limits are close to being reached.")

    order = {"over": 0, "warning": 1, "info": 2, "ok": 3}
    alerts.sort(key=lambda a: order[a["level"]])
    return {"month": month, "overall": overall, "categories": lines, "alerts": alerts,
            "projected": projected, "safe_daily": daily, "due": due, "set_aside": set_aside,
            "month_progress": round(today.day * 100 / days) if current else None}
