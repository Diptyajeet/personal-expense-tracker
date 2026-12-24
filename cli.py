"""Console app.  Run:  python cli.py   (add --demo to use sample data)"""
import sys
from datetime import date
from pathlib import Path

from tracker import account
from tracker.advisor import advise
from tracker.demo import demo_store
from tracker.export import to_csv
from tracker.money import fmt, to_paise
from tracker.quickadd import parse
from tracker.recurring import post_due
from tracker.store import CATEGORIES, FRIENDS, OVERALL, Store, flow_of, check_date, check_month

MARKS = {"over": "[!!]", "warning": "[! ]", "info": "[i ]", "ok": "[ok]"}
MENU = """
PERSONAL EXPENSE TRACKER
  1. Add expense          5. Delete transaction
  2. Add income           6. Set budget
  3. View transactions    7. Budget Advisor
  4. Edit transaction     8. Export month to CSV
  9. Quick add            0. Exit"""


def ask(label, check=str, default=None):
    """Ask until the answer is valid. Enter accepts the default."""
    hint = f" [{default}]" if default not in (None, "") else ""
    while True:
        answer = input(f"{label}{hint}: ").strip()
        if not answer and default is not None:
            return default
        try:
            return check(answer)
        except ValueError as error:
            print(f"  {error}")


def ask_choice(label, options, default=None):
    for number, option in enumerate(options, 1):
        print(f"  {number:>2}. {option}")

    def check(answer):
        if answer.isdecimal() and 1 <= int(answer) <= len(options):
            return options[int(answer) - 1]
        raise ValueError(f"Enter a number from 1 to {len(options)}.")
    return ask(label, check, default)


def ask_month():
    return ask("Month (YYYY-MM)", check_month, date.today().isoformat()[:7])


def check_amount(answer):
    to_paise(answer)
    return answer


def check_id(answer):
    if not answer.isdecimal() or len(answer) > 15:
        raise ValueError("Enter the ID number shown in the transaction list.")
    return int(answer)


def ask_transaction(kind, old=None):
    old = old or {}
    amount = f"{old['amount_paise'] / 100:.2f}" if old else None
    entry = {
        "type": kind,
        "amount": ask("Amount", check_amount, amount),
        "category": ask_choice("Category", CATEGORIES[kind], old.get("category")),
        "date": ask("Date (YYYY-MM-DD)", check_date, old.get("date") or date.today().isoformat()),
        "note": ask("Note (optional)", default=old.get("note", "")),
    }
    if entry["category"] == FRIENDS:
        entry["person"] = ask("Friend", default=old.get("person", ""))
    return entry


def show_alerts(report, levels=("over", "warning", "info", "ok")):
    for item in report["alerts"]:
        if item["level"] in levels:
            print(f"  {MARKS[item['level']]} {item['title']}\n       {item['detail']}")


def add(store, kind):
    save(store, ask_transaction(kind))


def quick_add(store):
    entry = parse(store, input("What happened? (for example: 250 lunch yesterday): "))
    print(f"  {entry['type'].replace('_', ' ').capitalize()} of {fmt(to_paise(entry['amount']))}, {entry['category']},"
          f" {entry['date']}, {entry['note'] or 'no note'}")
    if input("Save this? (y/n): ").strip().lower() == "y":
        save(store, entry)
    else:
        print("Nothing was saved.")


def save(store, entry):
    row = store.add(entry)
    print(f"\nSaved {row['type'].replace('_', ' ')} of {fmt(row['amount_paise'])} in {row['category']}.")
    if row["type"] == "expense":
        show_alerts(advise(store, row["date"][:7]), ("over", "warning"))


def view(store):
    month = ask_month()
    rows = store.list(month)
    if not rows:
        print("No transactions in this month.")
        return
    print(f"\n{'ID':>4}  {'Date':<10}  {'Category':<14}{'Amount':>15}  Note")
    print("-" * 70)
    for row in rows:
        sign = "+" if flow_of(row["type"]) == "in" else "-"
        print(f"{row['id']:>4}  {row['date']:<10}  {row['category']:<14}"
              f"{sign + fmt(row['amount_paise']):>15}  {row['note']}")
    totals = store.totals(month)
    print("-" * 70)
    print(f"Income {fmt(totals['income'])}   Expenses {fmt(totals['expense'])}"
          f"   Balance {fmt(totals['balance'])}")
    if bank := account.status(store, month):
        print(f"In the bank on {bank['date']}: {fmt(bank['balance'])}")


def edit(store):
    old = store.get(ask("Transaction ID", check_id))
    print("Press Enter to keep the current value.")
    store.update(old["id"], ask_transaction(old["type"], old))
    print("Transaction updated.")


def delete(store):
    row = store.get(ask("Transaction ID", check_id))
    print(f"  {row['date']}  {row['category']}  {fmt(row['amount_paise'])}  {row['note']}")
    if input("Delete this transaction? (y/n): ").strip().lower() == "y":
        store.delete(row["id"])
        print("Transaction deleted.")
    else:
        print("Nothing was deleted.")


def set_budget(store):
    month = ask_month()
    category = ask_choice("Budget for", [OVERALL, *CATEGORIES["expense"]])

    def check(answer):
        to_paise(answer, allow_zero=True)
        return answer
    amount = ask("Monthly limit (0 removes it)", check)
    limits = store.set_budgets(month, {category: amount})
    if category in limits:
        print(f"{category} budget is {fmt(limits[category])} from {month} onwards.")
    else:
        print(f"{category} budget removed from {month} onwards.")


def advisor(store):
    report = advise(store, ask_month())
    print(f"\nBUDGET ADVISOR  {report['month']}")
    print(f"\n{'Category':<15}{'Spent':>13}{'Budget':>13}{'Left':>13}  Used")
    print("-" * 72)
    for line in [report["overall"], *report["categories"]]:
        if line["limit"]:
            filled = min(line["percent"], 100) // 10
            bar = "#" * filled + "." * (10 - filled)
            print(f"{line['category']:<15}{fmt(line['spent']):>13}{fmt(line['limit']):>13}"
                  f"{fmt(line['remaining']):>13}  {bar} {line['percent']}%")
        else:
            print(f"{line['category']:<15}{fmt(line['spent']):>13}{'not set':>13}")
    if report["projected"] is not None:
        print(f"\nForecast for the whole month: {fmt(report['projected'] // 100 * 100)}")
    if report["safe_daily"] is not None:
        print(f"Safe to spend per day: {fmt(report['safe_daily'] // 100 * 100)}")
    print("\nAlerts")
    show_alerts(report)


def export(store):
    month = ask_month()
    path = Path(f"expenses-{month}.csv")
    path.write_text(to_csv(store.list(month)), encoding="utf-8", newline="")
    print(f"Saved {path.resolve()}")


def main():
    for stream in (sys.stdout, sys.stdin):
        stream.reconfigure(encoding="utf-8")
    store = demo_store() if "--demo" in sys.argv else Store()
    if posted := post_due(store):
        print(f"Recorded {posted} recurring payment(s) that came due.")
    actions = {"1": lambda s: add(s, "expense"), "2": lambda s: add(s, "income"), "3": view,
               "4": edit, "5": delete, "6": set_budget, "7": advisor, "8": export, "9": quick_add}
    try:
        while True:
            print(MENU)
            choice = input("Choose an option: ").strip()
            if choice == "0":
                break
            if choice not in actions:
                print("Enter a number from the menu.")
                continue
            try:
                actions[choice](store)
            except (ValueError, LookupError, OSError) as error:
                print(f"  {error}")
    except (EOFError, KeyboardInterrupt):
        print()
    print("Goodbye.")


if __name__ == "__main__":
    main()
