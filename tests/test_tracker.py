"""Run from the project folder:  python -m unittest discover tests"""
import sqlite3
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tracker import goals, recurring
from tracker.advisor import advise
from tracker.api import create_app
from tracker.export import to_csv
from tracker.importer import import_csv, read_csv
from tracker.money import fmt, to_paise
from tracker.quickadd import parse
from tracker.store import Store, shift_month


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Store(Path(folder.name) / "test.db")

    def spend(self, amount, category="Food", day="2026-01-10", kind="expense", note=""):
        return self.store.add({"type": kind, "amount": amount, "category": category,
                               "date": day, "note": note})

    def titles(self, month="2026-01", today=date(2026, 3, 1)):
        return [a["title"] for a in advise(self.store, month, today)["alerts"]]


class MoneyTests(unittest.TestCase):
    def test_parse_and_format(self):
        self.assertEqual(to_paise("1,250.50"), 125050)
        self.assertEqual(fmt(12345600), "₹1,23,456")
        self.assertEqual(fmt(-5005), "-₹50.05")
        self.assertEqual(fmt(99900), "₹999")

    def test_rejects_bad_amounts(self):
        for bad in ("", "abc", "0", "-5", "nan", "inf", "1e30", None):
            with self.assertRaises(ValueError, msg=bad):
                to_paise(bad)


class StoreTests(Base):
    def test_add_update_delete_and_totals(self):
        self.spend(1000, "Salary", kind="income")
        row = self.spend("0.10")
        self.spend("0.20")
        self.assertEqual(self.store.totals("2026-01")["balance"], 100000 - 30)
        self.store.update(row["id"], {**row, "amount": 5, "note": "tea"})
        self.assertEqual(self.store.get(row["id"])["note"], "tea")
        self.store.delete(row["id"])
        with self.assertRaises(LookupError):
            self.store.get(row["id"])

    def test_rejects_bad_input(self):
        for bad in ({"day": "2026-02-30"}, {"day": "20260110"}, {"category": "Salary"},
                    {"kind": "gift"}, {"note": "x" * 201}):
            with self.assertRaises(ValueError, msg=bad):
                self.spend(10, **bad)

    def test_budget_carries_forward_until_changed(self):
        self.store.set_budgets("2026-01", {"Food": 500})
        self.store.set_budgets("2026-03", {"Food": 0})
        self.assertEqual(self.store.budgets("2025-12"), {})
        self.assertEqual(self.store.budgets("2026-02"), {"Food": 50000})
        self.assertEqual(self.store.budgets("2026-03"), {})

    def test_shift_month_across_years(self):
        self.assertEqual(shift_month("2026-01", -1), "2025-12")
        self.assertEqual(shift_month("2025-12", 1), "2026-01")

    def test_csv_neutralises_formulas(self):
        self.spend(10, note="=1+1")
        self.assertIn("10.00,'=1+1", to_csv(self.store.list("2026-01")))


class AdvisorTests(Base):
    def test_status_thresholds(self):
        self.store.set_budgets("2026-01", {"Food": 100})
        for add, status in ((79, "ok"), (1, "warning"), (20, "warning"), ("0.01", "over")):
            self.spend(add)
            line = advise(self.store, "2026-01", date(2026, 3, 1))["categories"][0]
            self.assertEqual(line["status"], status)
        self.assertIn("Food budget exceeded by ₹0.01", self.titles())

    def test_pace_alert_and_daily_limit(self):
        self.store.set_budgets("2026-01", {"Overall": 3100})
        self.spend(2000)
        report = advise(self.store, "2026-01", date(2026, 1, 10))
        self.assertEqual(report["projected"], 620000)
        self.assertEqual(report["safe_daily"], 110000 // 22)
        self.assertIn("On pace to finish ₹3,100 over budget", [a["title"] for a in report["alerts"]])

    def test_rent_is_not_multiplied_in_forecast(self):
        self.store.set_budgets("2026-01", {"Overall": 20000})
        self.spend(12000, "Rent", "2026-01-01")
        self.spend(1000)
        report = advise(self.store, "2026-01", date(2026, 1, 10))
        self.assertEqual(report["projected"], 1300000 + 210000)

    def test_fully_paid_rent_is_not_a_warning(self):
        self.store.set_budgets("2026-01", {"Rent": 12000})
        self.spend(12000, "Rent")
        self.assertEqual(self.titles(), ["You are within budget"])

    def test_no_forecast_early_or_for_past_months(self):
        self.store.set_budgets("2026-01", {"Overall": 3100})
        self.spend(2000, day="2026-01-01")
        self.assertIsNone(advise(self.store, "2026-01", date(2026, 1, 3))["projected"])
        self.assertIsNone(advise(self.store, "2026-01", date(2026, 2, 3))["projected"])

    def test_other_alerts(self):
        self.assertEqual(self.titles(), ["No budget set for this month"])
        self.spend(100, "Salary", kind="income")
        self.spend(100, day="2025-12-10")
        self.spend(150)
        titles = self.titles()
        self.assertIn("You spent ₹50 more than you earned", titles)
        self.assertIn("Food is up ₹50 on last month", titles)


class RecurringTests(Base):
    def rule(self, day="2026-01-31", frequency="monthly", today=date(2026, 1, 31)):
        return recurring.add_rule(self.store, {
            "type": "expense", "amount": 500, "category": "Bills", "note": "Internet",
            "date": day, "frequency": frequency}, today)

    def dates(self):
        return sorted(t["date"] for t in self.store.search()["items"])

    def test_posts_each_date_once_and_keeps_the_31st(self):
        self.rule()
        self.assertEqual(recurring.post_due(self.store, date(2026, 3, 31)), 2)
        self.assertEqual(recurring.post_due(self.store, date(2026, 3, 31)), 0)
        self.assertEqual(self.dates(), ["2026-01-31", "2026-02-28", "2026-03-31"])

    def test_deleted_payment_does_not_come_back(self):
        self.rule()
        self.store.delete(self.store.search()["items"][0]["id"])
        recurring.post_due(self.store, date(2026, 2, 1))
        self.assertEqual(self.dates(), [])

    def test_resume_skips_missed_dates(self):
        rule = self.rule("2026-01-01", "weekly", date(2026, 1, 1))
        recurring.set_active(self.store, rule["id"], False, date(2026, 1, 2))
        self.assertEqual(recurring.post_due(self.store, date(2026, 1, 20)), 0)
        self.assertEqual(recurring.upcoming(self.store, "2026-12-31"), [])
        resumed = recurring.set_active(self.store, rule["id"], True, date(2026, 1, 20))
        self.assertEqual(resumed["next_date"], "2026-01-22")
        self.assertEqual(self.dates(), ["2026-01-01"])

    def test_forecast_and_daily_limit_include_upcoming_payments(self):
        self.store.set_budgets("2026-01", {"Overall": 3000})
        self.spend(1000)
        self.rule("2026-01-25", today=date(2026, 1, 10))
        report = advise(self.store, "2026-01", date(2026, 1, 10))
        self.assertEqual(report["projected"], 100000 + 210000 + 50000)
        self.assertEqual(report["safe_daily"], 150000 // 22)


class GoalTests(Base):
    def test_saving_and_withdrawing(self):
        goal = goals.add_goal(self.store, {"name": "Trip", "target": 1000})
        goals.move_money(self.store, goal["id"], 400)
        with self.assertRaises(ValueError):
            goals.move_money(self.store, goal["id"], 401, withdraw=True)
        goal = goals.move_money(self.store, goal["id"], 100, withdraw=True)
        self.assertEqual((goal["saved"], goal["percent"]), (30000, 30))
        goals.delete_goal(self.store, goal["id"])
        self.assertEqual(goals.list_goals(self.store), [])

    def test_monthly_amount_needed(self):
        goals.add_goal(self.store, {"name": "Trip", "target": 1000, "target_date": "2999-05-10"})
        goal = goals.list_goals(self.store, date(2999, 1, 20))[0]
        self.assertEqual(goal["monthly_needed"], 25000)


class QuickAddTests(Base):
    TODAY = date(2026, 12, 22)  # a Tuesday

    def test_reads_plain_sentences(self):
        for text, want in {
            "250 lunch yesterday": ("expense", "250", "Food", "Lunch", "2026-12-21"),
            "uber to office ₹1,250.50": ("expense", "1250.50", "Transport", "Uber to office", "2026-12-22"),
            "+1.5k from Asha on friday": ("income", "1500.00", "Other", "From Asha", "2026-12-18"),
            "salary 45k 1 dec": ("income", "45000.00", "Salary", "Salary", "2026-12-01"),
            "rs 300 for movie 3 days ago": ("expense", "300", "Entertainment", "Movie", "2026-12-19"),
            "shoes 900 30 dec": ("expense", "900", "Shopping", "Shoes", "2025-12-30"),
            "99": ("expense", "99", "Other", "", "2026-12-22"),
        }.items():
            with self.subTest(text):
                got = parse(self.store, text, self.TODAY)
                self.assertEqual(tuple(got[k] for k in ("type", "amount", "category", "note", "date")), want)

    def test_needs_an_amount(self):
        with self.assertRaises(ValueError):
            parse(self.store, "lunch yesterday", self.TODAY)

    def test_learns_from_history(self):
        self.spend(100, "Health", note="Lunch")
        self.assertEqual(parse(self.store, "90 lunch")["category"], "Health")


class ImportTests(Base):
    def test_own_export_round_trips(self):
        self.spend(10, note="=1+1")
        self.spend(2000, "Salary", kind="income")
        text = to_csv(self.store.list("2026-01"))
        self.assertEqual({r["status"] for r in read_csv(self.store, text)}, {"duplicate"})
        for row in self.store.list("2026-01"):
            self.store.delete(row["id"])
        self.assertEqual(import_csv(self.store, text), {"added": 2, "skipped": 0})
        self.assertEqual({r["note"] for r in self.store.list("2026-01")}, {"=1+1", ""})

    def test_bank_statement(self):
        rows = read_csv(self.store, "Txn Date,Narration,Debit,Credit\n05/01/2026,UBER trip,\"1,250.00\",\n"
                                    "06/01/2026,Salary,0.00,45000\n99/99/2026,Bad,1,\n07/01/2026,Empty,,\n")
        self.assertEqual([r["status"] for r in rows], ["new", "new", "error", "error"])
        self.assertEqual((rows[0]["type"], rows[0]["category"], rows[0]["date"]),
                         ("expense", "Transport", "2026-01-05"))
        self.assertEqual(rows[1]["type"], "income")

    def test_signed_amounts(self):
        rows = read_csv(self.store, "Date,Description,Amount\n2026-01-05,Tea,-20\n2026-01-05,Gift,500\n")
        self.assertEqual([r["type"] for r in rows], ["expense", "income"])


class SearchTests(Base):
    def test_filters_and_totals(self):
        self.spend(10, note="100% juice")
        self.spend(20, note="tea", day="2025-01-01")
        self.assertEqual(self.store.search(text="100%")["count"], 1)
        self.assertEqual(self.store.search(text="%")["count"], 1)
        found = self.store.search(limit=1)
        self.assertEqual((found["count"], found["expense"], len(found["items"])), (2, 3000, 1))

    def test_suggested_budgets_and_unusual_payments(self):
        for day in range(1, 6):
            self.spend(101, day=f"2025-12-0{day}")
        self.assertEqual(self.store.suggest_budgets("2026-01"), {"Food": 60000, "Overall": 60000})
        self.spend(900, note="Party")
        self.assertIn("Unusually large: Party, ₹900", self.titles())


class UpgradeTests(unittest.TestCase):
    def test_opens_a_database_from_the_first_version(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "old.db"
            db = sqlite3.connect(path)
            db.executescript("CREATE TABLE transactions (id INTEGER PRIMARY KEY, type TEXT, amount_paise"
                             " INTEGER, category TEXT, note TEXT, date TEXT);"
                             "INSERT INTO transactions VALUES (1,'expense',500,'Food','','2026-01-01');")
            db.close()
            self.assertIsNone(Store(path).get(1)["recurring_id"])


class ApiTests(Base):
    def setUp(self):
        super().setUp()
        self.client = TestClient(create_app(self.store), base_url="http://localhost")

    def call(self, method, path, body=None, headers=None):
        reply = self.client.request(method, path, json=body, headers=headers)
        return reply.status_code, reply.json()

    def test_full_flow(self):
        body = {"type": "expense", "amount": "90", "category": "Food", "date": "2026-01-05"}
        status, row = self.call("POST", "/api/transactions", body)
        self.assertEqual(status, 201)
        path = f"/api/transactions/{row['id']}"
        self.assertEqual(self.call("PUT", path, {**body, "amount": "95"})[1]["amount_paise"], 9500)
        self.call("PUT", "/api/budgets", {"month": "2026-01", "limits": {"Food": "100", "Rent": ""}})
        overview = self.call("GET", "/api/overview?month=2026-01")[1]
        self.assertEqual(overview["advisor"]["categories"][0]["status"], "warning")
        self.assertEqual((overview["daily"][3], overview["daily"][4]), (0, 9500))
        self.assertEqual(len(self.call("GET", "/api/budgets?month=2026-01")[1]["categories"]), 10)
        self.assertEqual(self.client.get("/api/export").text.count("\r\n"), 2)
        self.assertEqual(self.call("DELETE", path)[0], 200)
        self.assertEqual(self.call("DELETE", path)[0], 404)

    def test_errors_and_local_only(self):
        self.assertEqual(self.call("POST", "/api/transactions", {"type": "expense"})[0], 400)
        self.assertEqual(self.call("GET", "/api/overview?month=2026-13")[0], 400)
        self.assertEqual(self.client.get("/api/categories", headers={"Host": "evil.com"}).status_code, 400)
        self.assertEqual(self.call("GET", "/api/categories", headers={"Origin": "http://evil.com"})[0], 403)
        self.assertEqual(self.call("DELETE", "/api/goals/9")[0], 404)


if __name__ == "__main__":
    unittest.main()
