"""SQLite storage and input validation for transactions and budgets.

Every other module (recurring, goals, plans, friends, rules, account) builds on this one.

Five kinds of entry are stored. Income and expenses are what you earn and spend. A refund takes
money off your spending. Transfers move your own money, so they change only the bank balance.
"""
import os
import re
import sqlite3
from calendar import monthrange
from contextlib import contextmanager
from datetime import date
from itertools import accumulate
from pathlib import Path

from .money import to_paise

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
OVERALL = "Overall"
FRIENDS = "Friends"
SPENDING = ["Food", "Groceries", "Rent", "Transport", "Bills", "Shopping",
            "Health", "Education", "Entertainment", "Other"]
MOVES = ["Investment", "Own account", FRIENDS]
CATEGORIES = {
    "expense": SPENDING,
    "income": ["Salary", "Freelance", "Allowance", "Interest", "Gift", "Other"],
    "refund": SPENDING, "transfer_out": MOVES, "transfer_in": MOVES,
}
MONEY_IN = ("income", "refund", "transfer_in")
# SQL for the effect of an entry on the bank balance, and on spending.
SIGNED = "CASE WHEN type IN ('income', 'refund', 'transfer_in') THEN amount_paise ELSE -amount_paise END"
SPENT = "CASE type WHEN 'expense' THEN amount_paise WHEN 'refund' THEN -amount_paise ELSE 0 END"

TRANSACTIONS = """
CREATE TABLE IF NOT EXISTS transactions (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    type         TEXT    NOT NULL
                 CHECK (type IN ('income', 'expense', 'refund', 'transfer_out', 'transfer_in')),
    amount_paise INTEGER NOT NULL CHECK (amount_paise > 0),
    category     TEXT    NOT NULL,
    note         TEXT    NOT NULL DEFAULT '',
    date         TEXT    NOT NULL,
    recurring_id INTEGER,
    person       TEXT    NOT NULL DEFAULT '',  -- the friend, for transfers in Friends
    split_id     INTEGER                       -- shared by the parts of one split payment
);
"""
SCHEMA = TRANSACTIONS + """
CREATE INDEX IF NOT EXISTS idx_transactions_date ON transactions (date);
-- A budget applies from its month onwards until a later month replaces it.
-- A limit of 0 means "no budget from this month on".
CREATE TABLE IF NOT EXISTS budgets (
    month       TEXT    NOT NULL,
    category    TEXT    NOT NULL,
    limit_paise INTEGER NOT NULL CHECK (limit_paise >= 0),
    PRIMARY KEY (month, category)
);
CREATE TABLE IF NOT EXISTS recurring (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    type         TEXT    NOT NULL CHECK (type IN ('income', 'expense')),
    amount_paise INTEGER NOT NULL CHECK (amount_paise > 0),
    category     TEXT    NOT NULL,
    note         TEXT    NOT NULL DEFAULT '',
    frequency    TEXT    NOT NULL CHECK (frequency IN ('weekly', 'monthly', 'yearly')),
    start_date   TEXT    NOT NULL,
    next_date    TEXT    NOT NULL,
    active       INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS goals (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT    NOT NULL,
    target_paise INTEGER NOT NULL CHECK (target_paise > 0),
    target_date  TEXT
);
-- Positive entries add money to a goal, negative entries take it out.
CREATE TABLE IF NOT EXISTS goal_entries (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    goal_id      INTEGER NOT NULL REFERENCES goals (id) ON DELETE CASCADE,
    amount_paise INTEGER NOT NULL,
    date         TEXT    NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
-- "Money going out to X is Food." Text is matched against notes and bank descriptions.
CREATE TABLE IF NOT EXISTS rules (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    text     TEXT NOT NULL,
    flow     TEXT NOT NULL CHECK (flow IN ('in', 'out')),
    type     TEXT NOT NULL,
    category TEXT NOT NULL,
    rename   TEXT NOT NULL DEFAULT ''
);
-- Big payments such as college fees. Each period is one payment, spread over its months.
CREATE TABLE IF NOT EXISTS plans (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT    NOT NULL,
    category     TEXT    NOT NULL,
    every_months INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS plan_periods (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    plan_id        INTEGER NOT NULL REFERENCES plans (id) ON DELETE CASCADE,
    start_month    TEXT    NOT NULL,
    due_date       TEXT    NOT NULL,
    amount_paise   INTEGER NOT NULL CHECK (amount_paise > 0),
    transaction_id INTEGER REFERENCES transactions (id) ON DELETE CASCADE  -- empty until paid
);
-- What a friend's running total was when you marked them as settled.
CREATE TABLE IF NOT EXISTS settled (person TEXT PRIMARY KEY, paise INTEGER NOT NULL);
"""


class NotFound(LookupError):
    """The requested record does not exist."""


def check_date(value):
    text = str(value)
    try:
        if len(text) != 10:
            raise ValueError
        day = date.fromisoformat(text)
    except ValueError:
        raise ValueError("Enter the date as YYYY-MM-DD, for example 2026-01-31.") from None
    if not 1900 <= day.year <= 9000:
        raise ValueError("The year must be 1900 or later.")
    return day.isoformat()


def check_month(month):
    if not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", str(month)) or str(month) < "1900":
        raise ValueError("Enter the month as YYYY-MM, for example 2026-01.")
    return str(month)


def shift_month(month, by):
    year, number = map(int, month.split("-"))
    index = year * 12 + number - 1 + by
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


def months_between(first, last):
    """Number of months from first to last, counting both."""
    (y1, m1), (y2, m2) = (map(int, m.split("-")) for m in (first, last))
    return (y2 - y1) * 12 + m2 - m1 + 1


def flow_of(kind):
    return "in" if kind in MONEY_IN else "out"


def clean_transaction(data):
    """Validate raw input and return the values ready to be stored."""
    kind = data.get("type")
    if kind not in CATEGORIES:
        raise ValueError("Type must be income, expense, refund or transfer.")
    category = data.get("category")
    if category not in CATEGORIES[kind]:
        raise ValueError(f"Choose a category from: {', '.join(CATEGORIES[kind])}.")
    note = str(data.get("note") or "").strip()
    if len(note) > 200:
        raise ValueError("Keep the note under 200 characters.")
    person = str(data.get("person") or "").strip()[:60] if category == FRIENDS else ""
    if category == FRIENDS and not person:
        raise ValueError("Enter the friend's name.")
    return (kind, to_paise(data.get("amount")), category, note, check_date(data.get("date")), person)


class Store:
    max_pages = None  # an optional size limit for the database file

    def __init__(self, path=None):
        self.path = Path(path or os.environ.get("EXPENSE_DB") or DATA_DIR / "expenses.db")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._upgrade()
        with self.connect() as db:
            db.executescript(SCHEMA)

    def _upgrade(self):
        """Rebuild the transactions table of an older version, keeping a copy of the file first."""
        db = sqlite3.connect(self.path)
        try:
            old = db.execute("SELECT sql FROM sqlite_master WHERE name = 'transactions'").fetchone()
            if old is None or "transfer_in" in old[0]:
                return
            copy = sqlite3.connect(self.path.with_name(f"{self.path.stem}-before-upgrade.db"))
            with copy:
                db.backup(copy)
            copy.close()
            names = [row[1] for row in db.execute("PRAGMA table_info(transactions)")]
            names = ", ".join(n for n in names if n in ("id", "type", "amount_paise", "category",
                                                        "note", "date", "recurring_id"))
            db.executescript(f"""BEGIN IMMEDIATE;
                ALTER TABLE transactions RENAME TO old_transactions;
                {TRANSACTIONS}
                INSERT INTO transactions ({names}) SELECT {names} FROM old_transactions;
                DROP TABLE old_transactions;
                COMMIT;""")
        finally:
            db.close()

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        if self.max_pages:
            db.execute(f"PRAGMA max_page_count = {int(self.max_pages)}")
        try:
            with db:  # commits on success, rolls back on error
                yield db
        finally:
            db.close()

    # --- transactions ---
    def add(self, data):
        values = clean_transaction(data)
        with self.connect() as db:
            new_id = db.execute(
                "INSERT INTO transactions (type, amount_paise, category, note, date, person)"
                " VALUES (?, ?, ?, ?, ?, ?)", values).lastrowid
        return self.get(new_id)

    def get(self, tx_id):
        with self.connect() as db:
            row = db.execute("SELECT * FROM transactions WHERE id = ?", (tx_id,)).fetchone()
        if row is None:
            raise NotFound(f"There is no transaction with ID {tx_id}.")
        return dict(row)

    def update(self, tx_id, data):
        old = self.get(tx_id)
        values = clean_transaction(data)
        if old["split_id"] and (old["type"], old["amount_paise"], old["date"]) != \
                (values[0], values[1], values[4]):
            raise ValueError("This is part of a split payment. To change its type, amount or date,"
                             " delete it and add it again.")
        with self.connect() as db:
            db.execute("UPDATE transactions SET type = ?, amount_paise = ?, category = ?,"
                       " note = ?, date = ?, person = ? WHERE id = ?", (*values, tx_id))
        return self.get(tx_id)

    def delete(self, tx_id):
        """Delete an entry. The parts of a split payment are deleted together."""
        removed = self.get(tx_id)
        with self.connect() as db:
            db.execute("DELETE FROM transactions WHERE id = ? OR split_id = ?",
                       (tx_id, removed["split_id"]))
        return removed

    def list(self, month):
        with self.connect() as db:
            rows = db.execute("SELECT * FROM transactions WHERE substr(date, 1, 7) = ?"
                              " ORDER BY date DESC, id DESC", (check_month(month),))
            return [dict(row) for row in rows]

    def add_many(self, items):
        """Add several transactions at once: either all are saved or none."""
        rows = [clean_transaction(item) for item in items]
        with self.connect() as db:
            db.executemany("INSERT INTO transactions (type, amount_paise, category, note, date,"
                           " person) VALUES (?, ?, ?, ?, ?, ?)", rows)
        return len(rows)

    def search(self, month=None, text="", kind="", category="", limit=50, offset=0):
        """Filter transactions, newest first, with totals for everything that matched."""
        where, values = ["1 = 1"], []
        if month:
            where.append("substr(date, 1, 7) = ?")
            values.append(check_month(month))
        if kind == "transfer":
            where.append("type IN ('transfer_out', 'transfer_in')")
        elif kind:
            where.append("type = ?")
            values.append(kind)
        if category:
            where.append("category = ?")
            values.append(category)
        for word in text.split():
            word = re.sub(r"([\\%_])", r"\\\1", word)
            where.append("(note LIKE ? ESCAPE '\\' OR category LIKE ? ESCAPE '\\'"
                         " OR person LIKE ? ESCAPE '\\')")
            values += [f"%{word}%"] * 3
        source = f"FROM transactions WHERE {' AND '.join(where)}"
        with self.connect() as db:
            totals = db.execute(
                "SELECT COUNT(*) AS count,"
                " COALESCE(SUM(CASE type WHEN 'income' THEN amount_paise END), 0) AS income,"
                f" COALESCE(SUM({SPENT}), 0) AS expense {source}",
                values).fetchone()
            rows = db.execute(f"SELECT * {source} ORDER BY date DESC, id DESC LIMIT ? OFFSET ?",
                              (*values, limit, offset))
            return {**dict(totals), "items": [dict(row) for row in rows]}

    # --- totals ---
    def totals(self, month):
        with self.connect() as db:
            income, expense = db.execute(
                "SELECT COALESCE(SUM(CASE type WHEN 'income' THEN amount_paise END), 0),"
                f" COALESCE(SUM({SPENT}), 0) FROM transactions WHERE substr(date, 1, 7) = ?",
                (check_month(month),)).fetchone()
        return {"month": month, "income": income, "expense": expense, "balance": income - expense}

    def spending(self, month):
        """Money spent in each category, less refunds."""
        with self.connect() as db:
            rows = db.execute(f"SELECT category, SUM({SPENT}) AS total FROM transactions"
                              " WHERE type IN ('expense', 'refund') AND substr(date, 1, 7) = ?"
                              " GROUP BY category", (check_month(month),))
            return {row["category"]: row["total"] for row in rows}

    def set_aside(self, month):
        """This month's share of each planned payment."""
        check_month(month)
        with self.connect() as db:
            rows = db.execute("SELECT p.name, p.category, d.* FROM plan_periods d JOIN plans p"
                              " ON p.id = d.plan_id WHERE d.start_month <= ?"
                              " AND substr(d.due_date, 1, 7) >= ?", (month, month)).fetchall()
        shares = []
        for row in rows:
            last = row["due_date"][:7]
            count = months_between(row["start_month"], last)
            share = row["amount_paise"] // count
            if month == last:  # the last month takes what rounding left over
                share = row["amount_paise"] - share * (count - 1)
            shares.append({"name": row["name"], "category": row["category"], "amount_paise": share})
        return shares

    def planned_ids(self):
        """Transactions that paid for a planned payment."""
        with self.connect() as db:
            return {row[0] for row in db.execute("SELECT transaction_id FROM plan_periods"
                                                 " WHERE transaction_id IS NOT NULL")}

    def budget_spending(self, month):
        """Spending as budgets see it: planned payments count as monthly shares."""
        spent = self.spending(month)
        with self.connect() as db:
            for row in db.execute("SELECT t.category, SUM(t.amount_paise) AS total FROM transactions t"
                                  " JOIN plan_periods d ON d.transaction_id = t.id"
                                  " WHERE substr(t.date, 1, 7) = ? GROUP BY t.category", (month,)):
                spent[row["category"]] = spent.get(row["category"], 0) - row["total"]
        for share in self.set_aside(month):
            spent[share["category"]] = spent.get(share["category"], 0) + share["amount_paise"]
        return {category: total for category, total in spent.items() if total}

    def daily(self, month):
        """Running total of budget spending for each day of the month."""
        with self.connect() as db:
            rows = db.execute(f"SELECT date, SUM({SPENT}) AS total FROM transactions"
                              " WHERE substr(date, 1, 7) = ? AND id NOT IN (SELECT transaction_id"
                              " FROM plan_periods WHERE transaction_id IS NOT NULL) GROUP BY date",
                              (check_month(month),))
            by_day = {int(row["date"][8:]): row["total"] for row in rows}
        by_day[1] = by_day.get(1, 0) + sum(s["amount_paise"] for s in self.set_aside(month))
        days = monthrange(*map(int, month.split("-")))[1]
        return list(accumulate(by_day.get(day, 0) for day in range(1, days + 1)))

    def trend(self, month, count=6):
        return [self.totals(shift_month(month, i - count + 1)) for i in range(count)]

    # --- budgets ---
    def set_budgets(self, month, limits):
        """Save {category: amount} from this month on. 0 or blank removes a budget."""
        check_month(month)
        if not isinstance(limits, dict):
            raise ValueError("Budgets must be given as category and amount pairs.")
        rows = []
        for category, amount in limits.items():
            if category != OVERALL and category not in CATEGORIES["expense"]:
                raise ValueError(f"Unknown budget category: {category}.")
            rows.append((month, category, to_paise(amount or 0, allow_zero=True)))
        with self.connect() as db:
            db.executemany("INSERT OR REPLACE INTO budgets VALUES (?, ?, ?)", rows)
        return self.budgets(month)

    def suggest_budgets(self, month):
        """Average of the last three months, ignoring empty months, rounded up to 100 rupees."""
        history = [spent for i in range(1, 4) if (spent := self.budget_spending(shift_month(month, -i)))]
        if not history:
            return {}
        history = [{**spent, OVERALL: sum(spent.values())} for spent in history]
        names = {name for spent in history for name in spent}
        return {name: -(-sum(s.get(name, 0) for s in history) // (len(history) * 10000)) * 10000
                for name in names if sum(s.get(name, 0) for s in history) > 0}

    def budgets(self, month):
        with self.connect() as db:
            rows = db.execute("SELECT category, limit_paise FROM budgets b WHERE month ="
                              " (SELECT MAX(month) FROM budgets WHERE category = b.category"
                              " AND month <= ?)", (check_month(month),))
            return {row["category"]: row["limit_paise"] for row in rows if row["limit_paise"]}
