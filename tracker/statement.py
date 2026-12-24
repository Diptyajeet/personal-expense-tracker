"""Reads SBI account statement PDFs. Every row is checked against the bank's running balance."""
import io
import re
from collections import Counter

from pypdf import PdfReader
from pypdf.errors import DependencyError, PyPdfError

from . import rules
from .quickadd import guess_category
from .rules import squash
from .store import FRIENDS, SIGNED, flow_of

MAX_PAGES = 300
NUMBER = r"[\d,]+\.\d\d"
ROW = re.compile(rf"(\d\d)/(\d\d)/(\d{{4}}) \d\d/\d\d/\d{{4}} (.+?) (?:-|\d{{6}}) "
                 rf"(?:-|({NUMBER})) ?(?:-|({NUMBER})) ({NUMBER})(?!\d)")
# Text found in the description (spaces ignored), the name to show and the category.
MERCHANTS = [
    ("amazonutilit", "Amazon Pay bills", "Bills"), ("amazonpay", "Amazon Pay", "Shopping"),
    ("amazon", "Amazon", "Shopping"), ("flipkart", "Flipkart", "Shopping"),
    ("meesho", "Meesho", "Shopping"), ("myntra", "Myntra", "Shopping"), ("ajio", "Ajio", "Shopping"),
    ("nykaa", "Nykaa", "Shopping"), ("lenskart", "Lenskart", "Shopping"),
    ("pantaloo", "Pantaloons", "Shopping"), ("titancompa", "Titan", "Shopping"),
    ("bewakoof", "Bewakoof", "Shopping"), ("atomberg", "Atomberg", "Shopping"),
    ("mdcomputers", "MD Computers", "Shopping"), ("headphonez", "Headphone Zone", "Shopping"),
    ("instmart", "Swiggy Instamart", "Groceries"),
    ("instamart", "Swiggy Instamart", "Groceries"), ("swiggyinst", "Swiggy Instamart", "Groceries"),
    ("blinkit", "Blinkit", "Groceries"), ("grofers", "Blinkit", "Groceries"),
    ("zepto", "Zepto", "Groceries"), ("bigbasket", "BigBasket", "Groceries"),
    ("swiggy", "Swiggy", "Food"), ("zomato", "Zomato", "Food"), ("dominos", "Domino's", "Food"),
    ("mioamor", "Mio Amore", "Food"), ("cafe", "", "Food"), ("restaurant", "", "Food"),
    ("metroqr", "Metro", "Transport"), ("irctc", "IRCTC", "Transport"), ("uber", "Uber", "Transport"),
    ("olacabs", "Ola", "Transport"), ("rapido", "Rapido", "Transport"),
    ("jioprep", "Jio prepaid", "Bills"), ("airtel", "Airtel", "Bills"),
    ("atmcardamc", "ATM card annual fee", "Bills"), ("iitmadras", "IIT Madras", "Education"),
    ("valvecorp", "Steam", "Entertainment"), ("eneba", "Eneba", "Entertainment"),
    ("jiostar", "JioStar", "Entertainment"), ("netflix", "Netflix", "Entertainment"),
    ("spotify", "Spotify", "Entertainment"), ("playstore", "Google Play", "Entertainment"),
    ("districtmo", "District", "Entertainment"), ("bookmyshow", "BookMyShow", "Entertainment"),
    ("ottcommerc", "OTT Commerce", "Entertainment"), ("atmcash", "ATM cash", "Other"),
]
INVESTMENTS = [("iccl", "Mutual fund"), ("mfautopay", "Mutual fund"), ("bsestarmf", "Mutual fund"),
               ("groww", "Groww"), ("nextbillion", "Groww"), ("zerodha", "Zerodha"),
               ("indianclearing", "Mutual fund"), ("indianc/fttransf", "Mutual fund")]


def _paise(text):
    return int(text.replace(",", "").replace(".", ""))


def read_text(data, password=""):
    try:
        pdf = PdfReader(io.BytesIO(data))
        if pdf.is_encrypted and not pdf.decrypt(password or ""):
            raise ValueError("That password did not open the PDF." if password
                             else "This PDF is locked. Enter its password.")
        if len(pdf.pages) > MAX_PAGES:
            raise ValueError(f"Use a statement of up to {MAX_PAGES} pages.")
        return " ".join(" ".join(page.extract_text() or "" for page in pdf.pages).split())
    except ValueError:
        raise
    except DependencyError:
        raise ValueError("The library for this PDF's encryption could not be loaded. Run"
                         " pip install -r requirements.txt, in a folder with a short path.") from None
    except (PyPdfError, KeyError, TypeError, IndexError, AttributeError, RecursionError,
            NotImplementedError):
        raise ValueError("This file could not be read as a PDF.") from None


def parse_rows(text):
    """Find the rows and prove that none was missed or misread."""
    body, found, summary = text.partition("Statement Summary")
    if not found or "State Bank of India" not in text:
        raise ValueError("Only SBI account statements can be read. For another bank, import a CSV.")
    totals = [_paise(n) for n in re.findall(NUMBER, summary)[:4]]
    period = re.search(r"Statement From : (\d\d)-(\d\d)-(\d{4}) to (\d\d)-(\d\d)-(\d{4})", text)
    if len(totals) < 4 or not period:
        raise ValueError("The summary at the end of this statement could not be read.")
    opening, debits, credits, closing = totals
    rows, balance, seen = [], opening, Counter()
    for match in ROW.finditer(body):
        day, month, year, details, debit, credit, after = match.groups()
        if bool(debit) == bool(credit):
            break
        paise = _paise(debit or credit)
        balance += paise if credit else -paise
        if balance != _paise(after):
            break
        seen["out" if debit else "in"] += paise
        rows.append({"date": f"{year}-{month}-{day}", "flow": "out" if debit else "in",
                     "paise": paise, "details": details})
    if (balance, seen["out"], seen["in"]) != (closing, debits, credits):
        raise ValueError("The rows do not add up to the bank's own totals, so nothing was read."
                         " Download the statement again and retry.")
    d1, m1, y1, d2, m2, y2 = period.groups()
    holder = re.search(r"Welcome: (?:(?:Mr|Mrs|Ms|Miss|Dr)\. )?([A-Z .]+?)(?= (?:Mr|Mrs|Ms|Miss|Dr)\.| [a-z])", text)
    return rows, {"start": f"{y1}-{m1}-{d1}", "end": f"{y2}-{m2}-{d2}", "opening": opening,
                  "closing": closing, "count": len(rows)}, holder[1] if holder else ""


def _name(details):
    """The payee's name, without account numbers, phone numbers or references."""
    if match := re.search(r"UPI/[CD]R/\d+/((?:M/S )?.+?) ?/", details):
        name = match[1]
    elif match := re.search(r"NEFT\*[^*]+\*[^*]+\*(.+?)(?:\*| \d{10,}|$)", details):
        name = match[1]
    elif match := re.search(r"IMPS/\d+/[A-Z]+-XX\d+- ?(.+?)/", details):
        name = match[1]
    else:
        name = re.sub(r"^(?:POS ATM PURCH OTHPG|CEMTEX DEP|DEP TFR|WDL TFR|CAS PRES CHQ|DIRECT DR)"
                      r"(?: INB)?", "", details)
        name = re.sub(r"IMPS\d+|Chq No\.|[A-Z]*XX+\d+", " ", name)
        name = re.sub(r"\bAT \d+ .*$|\S*\d{4,}(?=[A-Za-z])|\S*\d{4,}\S*", " ", name)
    name = " ".join(re.sub(r"[^\w&.' -]", " ", name).split()).strip(" -")
    return (name.title() if name.isupper() or name.islower() else name)[:60] or "Bank transaction"


def _classify(store, row, saved_rules, holder):
    """Your rules first, then well-known names, then how you filed the same name before."""
    text, flow = squash(row["details"]), row["flow"]
    known = next(((name, category) for key, name, category in MERCHANTS if key in text), None)
    name = (known and known[0]) or _name(row["details"])
    rule = rules.match(store, flow, row["details"], name, rules=saved_rules)
    if rule:
        return rule["type"], rule["category"], rule["rename"] or name
    move = "transfer_out" if flow == "out" else "transfer_in"
    if holder and squash(holder) in text:
        return move, "Own account", "Own account"
    if fund := next((label for key, label in INVESTMENTS if key in text), None):
        return move, "Investment", fund
    if flow == "out":
        return "expense", known[1] if known else guess_category(store, "expense", name), name
    if "interestcredit" in text:
        return "income", "Interest", "Bank interest"
    if known:  # shops only send money back
        return "refund", known[1], name
    if "rref" in text or "refund" in text:
        return "refund", "Other", "Refund"
    return "income", guess_category(store, "income", name), name


def read_statement(store, data, password=""):
    """Check a statement without saving. Each row is marked new or duplicate."""
    found, info, holder = parse_rows(read_text(data, password))
    saved_rules, rows, paid = rules.list_rules(store), [], {}
    for number, row in enumerate(found, 1):
        kind, category, note = _classify(store, row, saved_rules, holder)
        # A failed payment comes back with the reference of the original.
        back = re.search(r"UPI/(?:REVERSAL|REF)/(\d+)", row["details"])
        if back and row["flow"] == "in":
            kind, (category, note) = "refund", paid.get(back[1], ("Other", "Refund"))
        elif row["flow"] == "out" and (sent := re.search(r"UPI/DR/(\d+)/", row["details"])):
            if kind == "expense":
                paid[sent[1]] = (category, note)
        rows.append({"row": number, "status": "new", "type": kind, "category": category,
                     "note": note, "person": note if category == FRIENDS else "",
                     "amount": f"{row['paise'] / 100:.2f}", "date": row["date"]})
    mark_saved(store, rows)
    return {"rows": rows, "statement": info}


def mark_saved(store, rows):
    """Match by date, direction and amount, since you may have typed a different note.

    The parts of a split payment are added back together, because the bank shows one amount.
    """
    with store.connect() as db:
        saved = Counter((row["date"], row["total"]) for row in db.execute(
            f"SELECT date, SUM({SIGNED}) AS total FROM transactions"
            " GROUP BY date, COALESCE(split_id, -id)"))
    for row in rows:
        paise = round(float(row["amount"]) * 100) * (1 if flow_of(row["type"]) == "in" else -1)
        key = (row["date"], paise)
        if saved[key] > 0:
            row["status"] = "duplicate"
            saved[key] -= 1
