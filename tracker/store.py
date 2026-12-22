"""SQLite storage and input validation for transactions and budgets.

Recurring payments and savings goals build on this in recurring.py and goals.py.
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
CATEGORIES = {
    "expense": ["Food", "Groceries", "Rent", "Transport", "Bills", "Shopping",
                "Health", "Education", "Entertainment", "Other"],
    "income": ["Salary", "Freelance", "Allowance", "Interest", "Gift", "Other"],
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS transactions (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    type         TEXT    NOT NULL CHECK (type IN ('income', 'expense')),
    amount_paise INTEGER NOT NULL CHECK (amount_paise > 0),
    category     TEXT    NOT NULL,
    note         TEXT    NOT NULL DEFAULT '',
    date         TEXT    NOT NULL
);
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


def clean_transaction(data):
    """Validate raw input and return the values ready to be stored."""
    kind = data.get("type")
    if kind not in CATEGORIES:
        raise ValueError("Type must be income or expense.")
    category = data.get("category")
    if category not in CATEGORIES[kind]:
        raise ValueError(f"Choose a category from: {', '.join(CATEGORIES[kind])}.")
    note = str(data.get("note") or "").strip()
    if len(note) > 200:
        raise ValueError("Keep the note under 200 characters.")
    return (kind, to_paise(data.get("amount")), category, note, check_date(data.get("date")))


class Store:
    def __init__(self, path=None):
        self.path = Path(path or os.environ.get("EXPENSE_DB") or DATA_DIR / "expenses.db")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript(SCHEMA)
            columns = [row["name"] for row in db.execute("PRAGMA table_info(transactions)")]
            if "recurring_id" not in columns:  # databases made by the first version
                db.execute("ALTER TABLE transactions ADD COLUMN recurring_id INTEGER")

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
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
                "INSERT INTO transactions (type, amount_paise, category, note, date)"
                " VALUES (?, ?, ?, ?, ?)", values).lastrowid
        return self.get(new_id)

    def get(self, tx_id):
        with self.connect() as db:
            row = db.execute("SELECT * FROM transactions WHERE id = ?", (tx_id,)).fetchone()
        if row is None:
            raise NotFound(f"There is no transaction with ID {tx_id}.")
        return dict(row)

    def update(self, tx_id, data):
        self.get(tx_id)
        values = clean_transaction(data)
        with self.connect() as db:
            db.execute("UPDATE transactions SET type = ?, amount_paise = ?, category = ?,"
                       " note = ?, date = ? WHERE id = ?", (*values, tx_id))
        return self.get(tx_id)

    def delete(self, tx_id):
        removed = self.get(tx_id)
        with self.connect() as db:
            db.execute("DELETE FROM transactions WHERE id = ?", (tx_id,))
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
            db.executemany("INSERT INTO transactions (type, amount_paise, category, note, date)"
                           " VALUES (?, ?, ?, ?, ?)", rows)
        return len(rows)

    def search(self, month=None, text="", kind="", category="", limit=50, offset=0):
        """Filter transactions, newest first, with totals for everything that matched."""
        where, values = ["1 = 1"], []
        if month:
            where.append("substr(date, 1, 7) = ?")
            values.append(check_month(month))
        if kind:
            where.append("type = ?")
            values.append(kind)
        if category:
            where.append("category = ?")
            values.append(category)
        for word in text.split():
            word = re.sub(r"([\\%_])", r"\\\1", word)
            where.append("(note LIKE ? ESCAPE '\\' OR category LIKE ? ESCAPE '\\')")
            values += [f"%{word}%"] * 2
        source = f"FROM transactions WHERE {' AND '.join(where)}"
        with self.connect() as db:
            totals = db.execute(
                "SELECT COUNT(*) AS count,"
                " COALESCE(SUM(CASE type WHEN 'income' THEN amount_paise END), 0) AS income,"
                f" COALESCE(SUM(CASE type WHEN 'expense' THEN amount_paise END), 0) AS expense {source}",
                values).fetchone()
            rows = db.execute(f"SELECT * {source} ORDER BY date DESC, id DESC LIMIT ? OFFSET ?",
                              (*values, limit, offset))
            return {**dict(totals), "items": [dict(row) for row in rows]}

    # --- totals ---
    def totals(self, month):
        with self.connect() as db:
            rows = db.execute("SELECT type, SUM(amount_paise) AS total FROM transactions"
                              " WHERE substr(date, 1, 7) = ? GROUP BY type", (check_month(month),))
            found = {row["type"]: row["total"] for row in rows}
        income, expense = found.get("income", 0), found.get("expense", 0)
        return {"month": month, "income": income, "expense": expense, "balance": income - expense}

    def spending(self, month, until=None):
        """Expense totals by category, optionally only up to a given ISO date."""
        with self.connect() as db:
            rows = db.execute("SELECT category, SUM(amount_paise) AS total FROM transactions"
                              " WHERE type = 'expense' AND substr(date, 1, 7) = ? AND date <= ?"
                              " GROUP BY category", (check_month(month), until or "9999-12-31"))
            return {row["category"]: row["total"] for row in rows}

    def daily(self, month):
        """Running expense total for each day of the month."""
        with self.connect() as db:
            rows = db.execute("SELECT date, SUM(amount_paise) AS total FROM transactions"
                              " WHERE type = 'expense' AND substr(date, 1, 7) = ? GROUP BY date",
                              (check_month(month),))
            by_day = {int(row["date"][8:]): row["total"] for row in rows}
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
        history = [spent for i in range(1, 4) if (spent := self.spending(shift_month(month, -i)))]
        if not history:
            return {}
        history = [{**spent, OVERALL: sum(spent.values())} for spent in history]
        names = {name for spent in history for name in spent}
        return {name: -(-sum(s.get(name, 0) for s in history) // (len(history) * 10000)) * 10000
                for name in names}

    def budgets(self, month):
        with self.connect() as db:
            rows = db.execute("SELECT category, limit_paise FROM budgets b WHERE month ="
                              " (SELECT MAX(month) FROM budgets WHERE category = b.category"
                              " AND month <= ?)", (check_month(month),))
            return {row["category"]: row["limit_paise"] for row in rows if row["limit_paise"]}
