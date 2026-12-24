"""CSV import, and saving of rows from a CSV or a bank statement PDF."""
import csv
import io
import re
from collections import Counter
from datetime import datetime

from . import account, rules
from .money import to_paise
from .quickadd import guess_category
from .statement import mark_saved
from .store import CATEGORIES, FRIENDS, clean_transaction, flow_of

MAX_ROWS = 5000
HEADERS = {
    "date": ("date", "transaction date", "txn date", "value date"),
    "amount": ("amount", "transaction amount"),
    "debit": ("debit", "withdrawal", "withdrawals", "withdrawal amt", "debit amount"),
    "credit": ("credit", "deposit", "deposits", "deposit amt", "credit amount"),
    "note": ("note", "description", "narration", "details", "particulars", "remarks"),
    "type": ("type",),
    "category": ("category",),
    "person": ("person",),
}
DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d/%m/%y", "%d-%m-%y", "%d %b %Y",
                "%d-%b-%Y", "%d %B %Y")


def _date(text):
    for pattern in DATE_FORMATS:
        try:
            return datetime.strptime(text, pattern).date().isoformat()
        except ValueError:
            continue
    raise ValueError(f"Date not recognised: {text or 'empty'}.")


def _columns(header):
    names = [re.sub(r"\s*\(.*?\)|\.", "", h).strip().lower() for h in header]
    found = {field: names.index(name) for field, options in HEADERS.items()
             for name in reversed(options) if name in names}
    if "date" not in found or not {"amount", "debit", "credit"} & set(found):
        raise ValueError("The first row must name the columns, including Date and either "
                         "Amount or Debit and Credit.")
    return found


def _read_row(store, get):
    kind, amount = get("type").lower(), get("amount")
    if not amount:
        debit = re.sub(r"[^\d.]", "", get("debit"))
        amount, kind = (debit, "expense") if debit.strip("0.") else (get("credit"), "income")
    elif kind not in CATEGORIES:
        kind = "expense" if amount.lstrip("₹ ").startswith(("-", "(")) else "income"
    amount = re.sub(r"[^\d.]", "", amount)
    # Our own export adds a quote before = + - and @.
    note, person = (" ".join(re.sub(r"^'(?=[=+\-@])", "", get(name)).split())[:200]
                    for name in ("note", "person"))
    category = get("category")
    if category not in CATEGORIES[kind]:
        if rule := rules.match(store, flow_of(kind), note):
            kind, category, note = rule["type"], rule["category"], rule["rename"] or note
        else:
            category = guess_category(store, kind, note)
    if category == FRIENDS:
        person = person or note[:60]
    return {"type": kind, "amount": amount, "category": category, "note": note, "person": person,
            "date": _date(get("date"))}


def read_csv(store, text):
    """Check a CSV without saving. Each row is marked new, duplicate or error."""
    rows = list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))
    rows = [(number, row) for number, row in enumerate(rows, 1) if any(c.strip() for c in row)]
    if len(rows) < 2:
        raise ValueError("The file has no transactions.")
    if len(rows) > MAX_ROWS + 1:
        raise ValueError(f"Import at most {MAX_ROWS} rows at a time.")
    columns = _columns(rows[0][1])

    result = []
    for number, row in rows[1:]:
        def get(field):
            index = columns.get(field, len(row))
            return row[index].strip() if index < len(row) else ""
        try:
            item = _read_row(store, get)
            clean_transaction(item)
        except ValueError as error:
            result.append({"row": number, "status": "error", "message": str(error)})
            continue
        result.append({"row": number, "status": "new", **item})
    _mark_same(store, result)
    return result


def _mark_same(store, rows):
    """Mark rows already saved. Two identical rows in one file are both kept."""
    with store.connect() as db:
        saved = Counter(tuple(row) for row in
                        db.execute("SELECT type, amount_paise, note, date FROM transactions"))
    for row in rows:
        if row["status"] == "error":
            continue
        key = (row["type"], to_paise(row["amount"]), row["note"], row["date"])
        if saved[key] > 0:
            row["status"] = "duplicate"
            saved[key] -= 1


def save_rows(store, rows, statement=None):
    """Save the rows of a preview. They are compared again in case they were saved meanwhile."""
    if len(rows) > MAX_ROWS:
        raise ValueError(f"Import at most {MAX_ROWS} rows at a time.")
    rows = [{**row, "status": "new", "person": row.get("person") or str(row.get("note") or "")[:60]}
            for row in rows if row.get("status") != "error"]
    for row in rows:
        clean_transaction(row)
    (mark_saved if statement else _mark_same)(store, rows)
    added = store.add_many([row for row in rows if row["status"] == "new"])
    if statement:
        account.use_statement(store, int(statement["closing"]), statement["end"])
    return {"added": added, "skipped": len(rows) - added}
