"""Sample data for trying the app. It lives in its own file, never in your real data."""
from datetime import date, timedelta
from pathlib import Path

from . import account, friends, goals, plans, recurring, rules
from .store import DATA_DIR, Store, shift_month

# (day, category, rupees, note)
MONTH = [
    (2, "Groceries", 2400, "Monthly groceries"), (3, "Food", 180, "Coffee"),
    (5, "Transport", 1100, "Metro card"), (7, "Food", 640, "Dinner with friends"),
    (9, "Transport", 260, "Uber"), (11, "Food", 450, "Weekend lunch"),
    (13, "Shopping", 1299, "Shirt"), (16, "Groceries", 1350, "Vegetables and fruit"),
    (18, "Food", 420, "Takeaway"), (20, "Bills", 1480, "Electricity"),
    (22, "Transport", 310, "Uber"), (24, "Health", 560, "Pharmacy"), (27, "Food", 390, "Pizza"),
]
RULES = [
    (1, "income", "Salary", 45000, "Salary"), (1, "expense", "Rent", 12000, "Room rent"),
    (4, "expense", "Bills", 999, "Internet"), (9, "expense", "Entertainment", 649, "Netflix"),
    (28, "expense", "Entertainment", 119, "Spotify"),
]
FACTORS = [90, 104, 86, 110, 97, 128]  # percent, so the months differ


def demo_store(path=None, today=None):
    path = Path(path or DATA_DIR / "demo.db")
    today = today or date.today()
    for suffix in ("", "-journal"):
        Path(f"{path}{suffix}").unlink(missing_ok=True)
    store = Store(path)
    this_month = today.isoformat()[:7]
    first = shift_month(this_month, -5)
    store.set_budgets(first, {"Overall": 36000, "Food": 2500, "Groceries": 5500, "Rent": 12000,
                              "Transport": 2500, "Shopping": 3000, "Bills": 3500})
    rows = [{"type": "income", "category": "Freelance", "amount": 6000, "note": "Logo design",
             "date": f"{shift_month(this_month, -i)}-15"} for i in (0, 2, 3)]
    for i, factor in enumerate(FACTORS):
        rows += [{"type": "expense", "category": category, "amount": amount * factor // 100,
                  "note": note, "date": f"{shift_month(first, i)}-{day:02d}"}
                 for day, category, amount, note in MONTH]
    rows.append({"type": "expense", "category": "Shopping", "amount": 4299, "note": "Headphones",
                 "date": f"{this_month}-10"})
    store.add_many(row for row in rows if row["date"] <= today.isoformat())
    for day, kind, category, amount, note in RULES:
        recurring.add_rule(store, {"type": kind, "category": category, "amount": amount, "note": note,
                                   "date": f"{first}-{day:02d}", "frequency": "monthly"}, today)
    for name, target, saved, days in (("Emergency fund", 60000, 38500, None),
                                      ("New laptop", 65000, 21000, 200)):
        goal = goals.add_goal(store, {"name": name, "target": target, "target_date":
                              (date.today() + timedelta(days=days)).isoformat() if days else None})
        goals.move_money(store, goal["id"], saved)
    _shared_and_planned(store, today, this_month)
    return store


def _shared_and_planned(store, today, this_month):
    """Transfers, a refund, friends, a planned payment and a bank balance."""
    def ago(days):
        return (today - timedelta(days=days)).isoformat()

    for i in range(1, 6):
        store.add({"type": "transfer_out", "category": "Investment", "amount": 3000,
                   "note": "Index fund", "date": f"{shift_month(this_month, -i)}-06"})
    store.add({"type": "expense", "category": "Shopping", "amount": 899, "note": "Backpack",
               "date": ago(12)})
    store.add({"type": "refund", "category": "Shopping", "amount": 899, "note": "Backpack",
               "date": ago(8)})
    for shared in (
        {"action": "split", "person": "Asha", "amount": 1200, "share": 600, "category": "Food",
         "note": "Dinner", "date": ago(9)},
        {"action": "split", "person": "Rahul", "amount": 840, "share": 420,
         "category": "Entertainment", "note": "Movie tickets", "date": ago(20)},
        {"action": "received", "person": "Rahul", "amount": 420, "date": ago(15)},
        {"action": "owed", "person": "Meera", "amount": 350, "category": "Transport",
         "note": "Cab share", "date": ago(5)}):
        friends.record(store, shared)
    for i in (12, 6):
        store.add({"type": "expense", "category": "Education", "amount": 18000,
                   "note": "Semester fee", "date": f"{shift_month(this_month, 2 - i)}-10"})
    plans.add_plan(store, {"name": "Semester fee", "category": "Education", "amount": 18000,
                           "due_date": f"{shift_month(this_month, 2)}-10", "every_months": 6,
                           "start_month": shift_month(this_month, -3)}, today)
    rules.add_rule(store, {"text": "Index fund", "type": "transfer_out", "category": "Investment"})
    account.set_balance(store, 42350, today=today)
