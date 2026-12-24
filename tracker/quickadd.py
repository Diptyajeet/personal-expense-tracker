"""Smart entry: turns a line like "250 lunch yesterday" into a transaction.

The category is learned from how you filed similar notes before, then from keywords.
"""
import re
from collections import Counter
from datetime import date, timedelta

from . import rules
from .store import CATEGORIES, FRIENDS, flow_of

MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
KEYWORDS = {
    "expense": {
        "Food": "lunch dinner breakfast tea coffee snack snacks restaurant cafe pizza biryani "
                "swiggy zomato takeaway food meal",
        "Groceries": "grocery groceries vegetables fruit milk bread eggs supermarket bigbasket "
                     "blinkit zepto rice",
        "Rent": "rent hostel pg",
        "Transport": "uber ola taxi cab auto bus metro train petrol diesel fuel parking flight "
                     "rapido toll",
        "Bills": "electricity water gas internet wifi broadband mobile recharge phone bill bills",
        "Shopping": "clothes shirt shoes amazon flipkart myntra jeans dress shopping",
        "Health": "doctor medicine medicines pharmacy hospital gym dentist",
        "Education": "book books course tuition college exam fees school udemy",
        "Entertainment": "movie movies netflix spotify prime game games concert hotstar",
    },
    "income": {
        "Salary": "salary payday wages stipend", "Freelance": "freelance client project invoice",
        "Allowance": "allowance pocket", "Interest": "interest dividend",
        "Gift": "gift gifted cashback",
    },
}
INCOME_WORDS = set("salary payday wages stipend freelance dividend cashback received earned "
                   "income refund".split())
NUMBER = r"(?:₹|\brs\.?|\binr)?\s*(?<![\w.])(\d[\d,]*(?:\.\d+)?)(k)?(?![\w])"


def _words(text):
    return re.findall(r"[^\W\d_]+", text.lower())


def _take_date(text, today):
    """Find a date in the text. Returns the date and the text without it."""
    def cut(match):
        return text[:match.start()] + " " + text[match.end():]

    if match := re.search(r"\b\d{4}-\d{2}-\d{2}\b", text):
        try:
            return date.fromisoformat(match[0]), cut(match)
        except ValueError:
            pass
    if match := re.search(r"\b(today|yesterday)\b", text, re.I):
        return today - timedelta(days=match[1].lower() == "yesterday"), cut(match)
    if match := re.search(r"\b(\d{1,3}) days? ago\b", text, re.I):
        return today - timedelta(days=int(match[1])), cut(match)
    if match := re.search(rf"\b(?:on |last )?({'|'.join(DAYS)})\b", text, re.I):
        back = (today.weekday() - DAYS.index(match[1].lower())) % 7
        return today - timedelta(days=back or 7 * match[0].lower().startswith("last")), cut(match)
    names = "|".join(MONTHS)
    if match := re.search(rf"\b(?:on )?(\d{{1,2}})(?:st|nd|rd|th)? ({names})[a-z]*\b", text, re.I):
        month = MONTHS.index(match[2].lower()) + 1
        for year in (today.year, today.year - 1):
            try:
                day = date(year, month, int(match[1]))
            except ValueError:
                continue
            if day <= today:
                return day, cut(match)
    return today, text


def guess_category(store, kind, note):
    words = set(_words(note))
    if not words:
        return "Other"
    with store.connect() as db:
        past = db.execute("SELECT note, category FROM transactions WHERE type = ? AND note != ''"
                          " ORDER BY date DESC LIMIT 1000", (kind,)).fetchall()
    votes = Counter()
    for row in past:
        if row["note"].strip().lower() == note.strip().lower():
            votes[row["category"]] += 1
    if votes:
        return votes.most_common(1)[0][0]
    for category, keywords in KEYWORDS[kind].items():
        if words & set(keywords.split()):
            return category
    for row in past:
        votes[row["category"]] += len({w for w in words if len(w) > 3} & set(_words(row["note"])))
    best = votes.most_common(1)
    return best[0][0] if best and best[0][1] else "Other"


def parse(store, text, today=None):
    text = str(text)[:200]
    day, rest = _take_date(text, today or date.today())
    match = re.search(NUMBER, rest, re.I)
    if not match:
        raise ValueError("Include an amount, for example: 250 lunch yesterday.")
    amount = match[1].replace(",", "")
    if match[2]:
        amount = f"{float(amount) * 1000:.2f}"
    before, after = rest[:match.start()].rstrip(), rest[match.end():]
    plus = before.endswith("+")
    note = " ".join(f"{before.rstrip('+-')} {after}".split())
    note = re.sub(r"^(?:for|on|at|in)\s+|\s+(?:for|on|at|in)$", "", note, flags=re.I)
    kind = "income" if plus or INCOME_WORDS & set(_words(note)) else "expense"
    note = note[:1].upper() + note[1:]
    entry = {"type": kind, "amount": amount, "category": None, "note": note, "person": "",
             "date": day.isoformat()}
    if rule := rules.match(store, flow_of(kind), note):
        entry.update(type=rule["type"], category=rule["category"],
                     person=note[:60] if rule["category"] == FRIENDS else "")
    else:
        entry["category"] = guess_category(store, kind, note)
    return entry


assert all(set(KEYWORDS[kind]) <= set(CATEGORIES[kind]) for kind in KEYWORDS)
