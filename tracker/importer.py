"""CSV import for bank statements and for files exported from this app."""
import csv
import io
import re
from collections import Counter
from datetime import datetime

from .money import to_paise
from .quickadd import guess_category
from .store import CATEGORIES, clean_transaction

MAX_ROWS = 5000
HEADERS = {
    "date": ("date", "transaction date", "txn date", "value date"),
    "amount": ("amount", "transaction amount"),
    "debit": ("debit", "withdrawal", "withdrawals", "withdrawal amt", "debit amount"),
    "credit": ("credit", "deposit", "deposits", "deposit amt", "credit amount"),
    "note": ("note", "description", "narration", "details", "particulars", "remarks"),
    "type": ("type",),
    "category": ("category",),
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
    note = get("note")
    if re.match(r"'[=+\-@]", note):  # added by our own export
        note = note[1:]
    note = " ".join(note.split())[:200]
    category = get("category")
    if category not in CATEGORIES[kind]:
        category = guess_category(store, kind, note)
    return {"type": kind, "amount": amount, "category": category, "note": note,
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

    # Two identical rows in a file are both kept, unless they are already saved.
    with store.connect() as db:
        saved = Counter(tuple(row) for row in
                        db.execute("SELECT type, amount_paise, note, date FROM transactions"))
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
        key = (item["type"], to_paise(item["amount"]), item["note"], item["date"])
        status = "duplicate" if saved[key] else "new"
        saved[key] -= status == "duplicate"
        result.append({"row": number, "status": status, **item})
    return result


def import_csv(store, text):
    rows = read_csv(store, text)
    added = store.add_many([row for row in rows if row["status"] == "new"])
    return {"added": added, "skipped": len(rows) - added}
