"""Run from the project folder:  python -m unittest discover tests"""
import base64
import io
import sqlite3
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient
from pypdf import PdfReader, PdfWriter

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tracker import account, friends, goals, plans, recurring, reports, rules
from tracker.advisor import advise
from tracker.api import create_app
from tracker.export import to_csv
from tracker.importer import read_csv, save_rows
from tracker.public import VisitorStores
from tracker.money import fmt, to_paise
from tracker.quickadd import parse
from tracker.statement import read_statement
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
                    {"kind": "gift"}, {"kind": "transfer_out", "category": "Friends"}, {"note": "x" * 201}):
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
        self.assertEqual(save_rows(self.store, read_csv(self.store, text)), {"added": 2, "skipped": 0})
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
            store = Store(path)
            self.assertIsNone(store.get(1)["recurring_id"])
            store.add({"type": "refund", "amount": 2, "category": "Food", "date": "2026-01-02"})
            self.assertEqual(store.totals("2026-01")["expense"], 300)
            Store(path)  # opening it again changes nothing
            self.assertEqual(store.search()["count"], 2)
            self.assertTrue((Path(folder) / "old-before-upgrade.db").exists())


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


    def test_new_endpoints(self):
        self.call("PUT", "/api/balance", {"amount": "5000", "low": "2000"})
        month = date.today().isoformat()[:7]
        self.assertEqual(self.call("GET", f"/api/overview?month={month}")[1]["account"]["balance"], 500000)
        row = self.spend(600, day=date.today().isoformat(), note="Dinner")
        self.assertEqual(self.call("POST", f"/api/transactions/{row['id']}/split",
                                   {"person": "Asha", "share": "200"})[0], 200)
        self.assertEqual(self.call("GET", "/api/friends")[1]["friends"][0]["balance"], 20000)
        self.assertEqual(self.call("POST", "/api/friends/settle", {"name": "Asha"})[0], 200)
        self.assertEqual(self.call("POST", "/api/friends/delete", {"name": "Asha"})[0], 400)
        plan = {"name": "Fee", "category": "Education", "amount": 100, "due_date": "2999-01-01",
                "start_month": "2998-10"}
        status, plan = self.call("POST", "/api/plans", plan)
        self.assertEqual((status, plan["monthly"]), (201, 2500))
        self.assertEqual(self.call("DELETE", f"/api/plans/{plan['id']}")[0], 200)
        self.assertEqual(self.call("GET", "/api/reports?start=2026-04")[0], 200)
        rule = self.call("POST", "/api/rules", {"text": "dinner", "type": "expense", "category": "Food"})[1]
        self.assertEqual(self.call("DELETE", f"/api/rules/{rule['id']}")[0], 200)

    def test_pdf_upload(self):
        body = {"file": base64.b64encode(statement_pdf("secret")).decode()}
        self.assertIn("locked", self.call("POST", "/api/import/pdf", body)[1]["error"])
        status, found = self.call("POST", "/api/import/pdf", {**body, "password": "secret"})
        self.assertEqual((status, len(found["rows"])), (200, 8))
        self.assertEqual(self.call("POST", "/api/import", found)[1], {"added": 8, "skipped": 0})
        self.assertEqual(self.call("POST", "/api/import", found)[1], {"added": 0, "skipped": 8})
        self.assertEqual(self.call("POST", "/api/import/pdf", {"file": "aGVsbG8="})[0], 400)


class PublicTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.stores = VisitorStores(self.folder, limit=2)
        self.app = create_app(self.stores, ["demo.example"])

    def visitor(self, token):
        return TestClient(self.app, base_url="https://demo.example", cookies={"visitor": token * 32})

    def count(self, client):
        return client.get("/api/transactions").json()["count"]

    def test_visitors_are_separate(self):
        one, two = self.visitor("a"), self.visitor("b")
        before = self.count(one)
        self.assertGreater(before, 50)
        body = {"type": "expense", "amount": 90, "category": "Food", "date": "2026-01-05"}
        self.assertEqual(one.post("/api/transactions", json=body).status_code, 201)
        self.assertEqual((self.count(one), self.count(two)), (before + 1, before))
        self.count(self.visitor("c"))  # over the limit, so the visitor idle the longest is dropped
        self.assertFalse((self.folder / f"{'a' * 32}.db").exists())

    def test_cookies_hosts_and_limits(self):
        client = TestClient(self.app, base_url="https://demo.example")
        self.assertEqual(client.get("/api/categories").status_code, 400)
        self.assertTrue(client.get("/api/info").json()["public"])
        cookie = client.get("/").headers["set-cookie"].lower()
        for part in ("visitor=", "httponly", "secure", "samesite=lax"):
            self.assertIn(part, cookie)
        self.assertEqual(client.get("/api/categories").status_code, 200)
        client = self.visitor("d")
        self.assertEqual(client.get("/api/categories", headers={"Host": "evil.com"}).status_code, 400)
        self.assertEqual(client.get("/api/categories", headers={"Origin": "https://evil.com"}).status_code, 403)
        self.assertEqual(client.get("/api/categories", headers={"Origin": "https://demo.example"}).status_code, 200)
        self.assertEqual(client.get("/api/categories", headers={"Cookie": "visitor=../../data/expenses"}).status_code, 400)
        self.assertEqual(client.post("/api/import/pdf", json={"file": ""}).status_code, 400)
        self.assertEqual(client.post("/api/parse", json={"text": "x" * 1100000}).status_code, 413)

    def test_database_size_limit(self):
        client = self.visitor("e")
        row = {"status": "new", "type": "expense", "amount": "5", "category": "Food", "date": "2026-01-05", "person": ""}
        codes = [client.post("/api/import", json={"rows": [{**row, "row": i, "note": f"{batch}-{i} " + "n" * 180} for i in range(2500)]}).status_code
                 for batch in range(6)]
        self.assertEqual((codes[0], codes[-1]), (200, 507))


class TransferTests(Base):
    def test_refunds_reduce_spending_and_transfers_do_not_count(self):
        self.spend(1000)
        self.spend(300, kind="refund")
        self.spend(5000, "Investment", kind="transfer_out")
        self.assertEqual(self.store.totals("2026-01"),
                         {"month": "2026-01", "income": 0, "expense": 70000, "balance": -70000})
        self.assertEqual(self.store.spending("2026-01"), {"Food": 70000})
        self.assertEqual(self.store.daily("2026-01")[-1], 70000)
        self.assertEqual(self.store.search(kind="transfer")["count"], 1)

    def test_balance_and_warnings(self):
        self.assertIsNone(account.status(self.store, "2026-01", date(2026, 1, 20)))
        self.spend(200, day="2026-01-05")
        account.set_balance(self.store, 1500, low=1000, today=date(2026, 1, 20))
        self.spend(700, day="2026-01-21")
        self.spend(5000, "Salary", day="2026-01-25", kind="income")
        found = account.status(self.store, "2026-01", date(2026, 2, 3))
        self.assertEqual((found["balance"], found["lowest"], found["lowest_date"]),
                         (580000, 80000, "2026-01-21"))
        self.assertIn("Your balance fell to ₹800 on 21 January", self.titles(today=date(2026, 2, 3)))
        self.assertIn("Your bank balance is low: ₹800", self.titles(today=date(2026, 1, 22)))

    def test_upcoming_payment_that_empties_the_account(self):
        today = date(2026, 1, 10)
        account.set_balance(self.store, 5000, today=today)
        plans.add_plan(self.store, {"name": "Fee", "category": "Education", "amount": 4500,
                                    "due_date": "2026-01-30"}, today)
        self.assertIn("Your balance could drop to ₹500 by 30 January", self.titles(today=today))


class RuleTests(Base):
    def test_updates_old_entries_and_files_new_ones(self):
        old = self.spend(20, "Other", note="Maa Anon")
        refund = self.spend(20, "Other", kind="refund", note="Maa Anon")
        rule = rules.add_rule(self.store, {"text": "maa anon", "type": "expense", "category": "Food"})
        self.assertEqual(rule["changed"], 1)
        self.assertEqual(self.store.get(old["id"])["category"], "Food")
        self.assertEqual(self.store.get(refund["id"])["category"], "Other")
        self.assertEqual(parse(self.store, "30 maa anon")["category"], "Food")
        rules.add_rule(self.store, {"text": "Maa Anon", "type": "expense", "category": "Groceries"})
        self.assertEqual([r["category"] for r in rules.list_rules(self.store)], ["Groceries"])

    def test_longest_match_wins(self):
        for text, category in (("amazon", "Shopping"), ("amazon fresh", "Groceries")):
            rules.add_rule(self.store, {"text": text, "type": "expense", "category": category})
        self.assertEqual(rules.match(self.store, "out", "AMAZON FRESH IN")["category"], "Groceries")
        self.assertIsNone(rules.match(self.store, "in", "Amazon"))


class PlanTests(Base):
    PLAN = {"name": "College fee", "category": "Education", "amount": 1000,
            "due_date": "2026-03-15", "every_months": 6}

    def test_budget_sees_monthly_shares_instead_of_the_payment(self):
        plan = plans.add_plan(self.store, self.PLAN, date(2026, 1, 5))
        months = ["2025-12", "2026-01", "2026-02", "2026-03", "2026-04"]
        shares = [self.store.budget_spending(m).get("Education", 0) for m in months]
        self.assertEqual(shares, [0, 33333, 33333, 33334, 0])
        self.spend(1000, "Education", "2026-03-14")
        match = plans.get_plan(self.store, plan["id"], date(2026, 3, 14))["matches"][0]
        after = plans.mark_paid(self.store, plan["id"], match["id"], today=date(2026, 3, 14))
        self.assertEqual([self.store.budget_spending(m).get("Education", 0) for m in months[:4]], shares[:4])
        self.assertEqual(self.store.totals("2026-03")["expense"], 100000)
        self.assertEqual((after["start_month"], after["due_date"], after["paid"]),
                         ("2026-04", "2026-09-15", False))

    def test_paying_early_with_a_different_amount(self):
        plan = plans.add_plan(self.store, {**self.PLAN, "every_months": 0}, date(2026, 1, 5))
        done = plans.mark_paid(self.store, plan["id"], amount=900, day="2026-02-10", today=date(2026, 2, 10))
        self.assertTrue(done["paid"])
        self.assertEqual([self.store.budget_spending(m).get("Education", 0)
                          for m in ("2026-01", "2026-02", "2026-03")], [45000, 45000, 0])
        plans.delete_plan(self.store, plan["id"])
        self.assertEqual(self.store.budget_spending("2026-02"), {"Education": 90000})

    def test_suggests_a_repeating_fee(self):
        for day, amount in (("2025-06-25", 75000), ("2025-12-29", 73000), ("2026-07-03", 73500),
                            ("2025-11-21", 1200)):
            self.spend(amount, "Education", day, note="College")
        found = plans.suggest(self.store, date(2026, 12, 23))
        self.assertEqual([(s["every_months"], s["due_date"], s["count"]) for s in found],
                         [(6, "2027-01-03", 3)])


class FriendTests(Base):
    def record(self, action, amount, **more):
        return friends.record(self.store, {"action": action, "person": "Asha", "amount": amount,
                                           "category": "Food", "date": "2026-01-10", **more})

    def balance(self):
        return friends.list_friends(self.store)[0]["balance"]

    def test_only_my_share_is_spending(self):
        self.record("split", 600, share=250, note="Dinner")
        self.assertEqual((self.balance(), self.store.totals("2026-01")["expense"]), (25000, 35000))
        self.record("owed", 100, person="asha")
        self.assertEqual((self.balance(), self.store.totals("2026-01")["expense"]), (15000, 45000))
        account.set_balance(self.store, 1000, today=date(2026, 1, 9))
        self.assertEqual(account.status(self.store, "2026-01", date(2026, 1, 31))["balance"], 40000)
        self.record("received", 150)
        self.assertEqual((self.balance(), self.store.totals("2026-01")["income"]), (0, 0))

    def test_split_parts_stay_together(self):
        self.record("split", 600, share=600)
        self.assertEqual(self.store.totals("2026-01")["expense"], 0)
        with self.assertRaises(ValueError):
            self.record("split", 600, share=601)
        self.assertEqual(self.store.search()["count"], 1)
        row = self.spend(900)
        friends.split(self.store, row["id"], "Asha", 300)
        friends.split(self.store, row["id"], "Ravi", 300)
        with self.assertRaises(ValueError):
            self.store.update(row["id"], {**self.store.get(row["id"]), "amount": 5})
        self.store.delete(row["id"])
        self.assertEqual(self.store.search()["count"], 1)

    def test_track_settle_and_untrack(self):
        self.spend(500, "Other", note="Ravi")
        self.spend(200, "Other", kind="income", note="Ravi")
        self.assertEqual(friends.suggest(self.store)[0]["name"], "Ravi")
        self.assertEqual(friends.track(self.store, "Ravi")["changed"], 2)
        self.assertEqual(self.balance(), 30000)
        friends.settle(self.store, "Ravi")
        self.assertEqual(self.balance(), 0)
        friends.untrack(self.store, "Ravi")
        self.assertEqual(self.store.totals("2026-01")["expense"], 50000)
        self.assertEqual((friends.list_friends(self.store), rules.list_rules(self.store)), ([], []))


class ReportTests(Base):
    def test_twelve_months(self):
        self.spend(100, day="2026-04-01", note="Tea stall")
        self.spend(50, day="2027-03-31", note="tea stall")
        self.spend(30, day="2027-03-31", kind="refund", note="Tea stall")
        self.spend(70, day="2026-03-31")
        report = reports.yearly(self.store, "2026-04")
        self.assertEqual((report["expense"], report["previous_expense"]), (12000, 7000))
        self.assertEqual([(p["total"], p["count"]) for p in report["payees"]], [(12000, 2)])
        self.assertEqual(report["oldest"], "2026-03")


ROWS = """02/04/2026 02/04/2026 DEP TFR UPI/CR/1001/ASHA /ICIC/9000000000/hi 0097 AT 1 TOWN - - 500.00 1,500.00
03/04/2026 03/04/2026 WDL TFR UPI/DR/1002/Flipkart/YE SB/flipkart.h/UPI 0097 AT 1 TOWN - 200.00 - 1,300.00
04/04/2026 04/04/2026 CEMTEX DEP UPI/REVERSAL/1002/04 042026/1 - - 200.00 1,500.00
05/04/2026 05/04/2026 WDL TFR UPI/DR/1003/GROWW IN/HDFC/growwnbt.e/Paid 0097 AT 1 TOWN - 100.00 - 1,400.00
06/04/2026 06/04/2026 CAS PRES CHQ Chq No. 293392 ICI SOME PERSON 293392 50.00 - 1,350.00 1Page no. Balance
07/04/2026 07/04/2026 WDL TFR UPI/DR/1004/Maa Anon/YESB/q1/UPI 0097 AT 1 TOWN - 20.00- 1,330.00
08/04/2026 08/04/2026 DEP TFR TRANSFER FROM 0042 OF Mr. TEST USER AT 1 TOWN - - 70.00 1,400.00
25/06/2026 25/06/2026 INTEREST CREDIT - - 3.00 1,403.00"""
TEXT = f"""Account Summary Welcome: Mr. TEST USER Mr. TEST USER test@example.com
Statement From : 01-04-2026 to 30-06-2026 State Bank of India Balance
{ROWS}
Statement Summary : 01-04-2026 To 30-06-2026 1,000.00CR 370.00 773.00 1,403.00CR4 4"""


def statement_pdf(password="", text=TEXT):
    """A small real PDF with the given text, optionally locked."""
    lines = "".join(f"({line.replace('(', '').replace(')', '')}) Tj T*\n" for line in text.splitlines())
    stream = f"BT /F1 8 Tf 12 TL 20 700 Td\n{lines}ET".encode()
    objects = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
               b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 900 800]/Contents 4 0 R"
               b"/Resources<</Font<</F1 5 0 R>>>>>>",
               b"<</Length %d>>stream\n%s\nendstream" % (len(stream), stream),
               b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    out, places = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        places.append(len(out))
        out += b"%d 0 obj%s endobj\n" % (number, body)
    table = b"".join(b"%010d 00000 n \n" % place for place in places)
    out += b"xref\n0 6\n0000000000 65535 f \n%strailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" \
        % (table, len(out))
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(out)))
    if password:
        writer.encrypt(password, algorithm="RC4-128")
    result = io.BytesIO()
    writer.write(result)
    return result.getvalue()


class StatementTests(Base):
    def test_reads_and_classifies(self):
        rules.add_rule(self.store, {"text": "Maa Anon", "type": "expense", "category": "Food"})
        found = read_statement(self.store, statement_pdf())
        self.assertEqual([(r["type"], r["category"], r["note"]) for r in found["rows"]], [
            ("income", "Other", "Asha"), ("expense", "Shopping", "Flipkart"),
            ("refund", "Shopping", "Flipkart"), ("transfer_out", "Investment", "Groww"),
            ("expense", "Other", "Ici Some Person"), ("expense", "Food", "Maa Anon"),
            ("transfer_in", "Own account", "Own account"), ("income", "Interest", "Bank interest")])

    def test_skips_saved_rows_even_when_renamed_or_split(self):
        self.spend(20, day="2026-04-07", note="Sweets")
        friends.record(self.store, {"action": "split", "person": "Asha", "amount": 200, "share": 80,
                                    "category": "Shopping", "date": "2026-04-03"})
        found = read_statement(self.store, statement_pdf())
        self.assertEqual([r["row"] for r in found["rows"] if r["status"] == "duplicate"], [2, 6])
        self.assertEqual(save_rows(self.store, **found), {"added": 6, "skipped": 2})
        self.assertEqual(account.status(self.store, "2026-06", date(2026, 7, 1))["balance"], 140300)

    def test_older_statement_keeps_the_newer_balance(self):
        account.set_balance(self.store, 9000, today=date(2026, 9, 1))
        save_rows(self.store, **read_statement(self.store, statement_pdf()))
        self.assertEqual(account.status(self.store, "2026-09", date(2026, 9, 1))["balance"], 900000)

    def test_refuses_anything_that_does_not_add_up(self):
        for text in (TEXT.replace("20.00-", "21.00-"), TEXT.replace(ROWS.splitlines()[-1], ""),
                     TEXT.replace("State Bank of India", "Other Bank")):
            with self.assertRaises(ValueError):
                read_statement(self.store, statement_pdf(text=text))
        with self.assertRaises(ValueError):
            read_statement(self.store, statement_pdf("right"), "wrong")


if __name__ == "__main__":
    unittest.main()
