"""Twelve months at a glance: totals, categories and who you paid the most."""
from .store import SPENT, check_month, shift_month


def yearly(store, start):
    """Report on the 12 months from `start`, with the 12 months before for comparison."""
    check_month(start)
    months = [store.totals(shift_month(start, i)) for i in range(12)]
    before = [store.totals(shift_month(start, i - 12)) for i in range(12)]
    first, last = f"{start}-01", f"{shift_month(start, 12)}-01"
    with store.connect() as db:
        categories = [dict(row) for row in db.execute(
            f"SELECT category, SUM({SPENT}) AS total FROM transactions WHERE date >= ? AND date < ?"
            " AND type IN ('expense', 'refund') GROUP BY category HAVING total > 0"
            " ORDER BY total DESC", (first, last))]
        payees = [dict(row) for row in db.execute(
            f"SELECT MIN(note) AS name, SUM({SPENT}) AS total, SUM(type = 'expense') AS count"
            " FROM transactions WHERE date >= ? AND date < ? AND type IN ('expense', 'refund')"
            " AND note != '' GROUP BY LOWER(note) HAVING total > 0 ORDER BY total DESC LIMIT 10",
            (first, last))]
        oldest = db.execute("SELECT MIN(date) FROM transactions").fetchone()[0]
    return {"months": months, "income": sum(m["income"] for m in months),
            "expense": sum(m["expense"] for m in months),
            "previous_income": sum(m["income"] for m in before),
            "previous_expense": sum(m["expense"] for m in before),
            "categories": categories, "payees": payees, "oldest": oldest and oldest[:7]}
