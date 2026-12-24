"""The web backend: a JSON API over the tracker, plus the built frontend."""
import asyncio
import base64
import binascii
import sqlite3
from contextlib import asynccontextmanager
from datetime import date, timedelta
from pathlib import Path
from typing import Literal, Optional, Union
from urllib.parse import urlsplit

from fastapi import FastAPI, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import account, friends, goals, plans, recurring, reports, rules
from .advisor import advise
from .export import to_csv
from .importer import read_csv, save_rows
from .public import COOKIE, VisitorStores, is_visitor, new_visitor
from .quickadd import parse
from .statement import read_statement
from .store import CATEGORIES, NotFound, shift_month

DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
LOCAL = ("localhost", "127.0.0.1")
MAX_BODY = 12 * 1024 * 1024
PUBLIC_MAX_BODY = 1024 * 1024
Amount = Union[str, int, float]


class Transaction(BaseModel):
    type: str
    amount: Amount
    category: str
    date: str
    note: str = ""
    person: str = ""


class Recurring(Transaction):
    frequency: str


class Rule(BaseModel):
    text: str
    type: str
    category: str
    rename: str = ""


class Balance(BaseModel):
    amount: Amount
    low: Optional[Amount] = None


class Plan(BaseModel):
    name: str
    category: str
    amount: Amount
    due_date: str
    every_months: int = 0
    start_month: Optional[str] = None


class Paid(BaseModel):
    transaction_id: Optional[int] = None
    amount: Optional[Amount] = None
    date: Optional[str] = None


class Shared(BaseModel):
    action: str
    person: str
    amount: Amount
    share: Optional[Amount] = None
    category: str = "Other"
    note: str = ""
    date: Optional[str] = None


class Split(BaseModel):
    person: str
    share: Amount


class Person(BaseModel):
    name: str


class Pdf(BaseModel):
    file: str
    password: str = ""


class Statement(BaseModel):
    closing: int
    end: str


class Rows(BaseModel):
    rows: list[dict]
    statement: Optional[Statement] = None


class Active(BaseModel):
    active: bool


class Budgets(BaseModel):
    month: str
    limits: dict[str, Optional[Amount]]


class Goal(BaseModel):
    name: str
    target: Amount
    target_date: Optional[str] = None


class Move(BaseModel):
    amount: Amount
    withdraw: bool = False


class Text(BaseModel):
    text: str


def create_app(store, hosts=()):
    """`hosts` are the extra names this app answers to. A VisitorStores store makes it a public demo."""
    public = isinstance(store, VisitorStores)
    allowed = (*LOCAL, *hosts)
    max_body = PUBLIC_MAX_BODY if public else MAX_BODY

    @asynccontextmanager
    async def lifespan(app):
        async def keep_posting():
            while True:
                await asyncio.to_thread(recurring.post_due, store)
                await asyncio.sleep(600)
        if public:  # sample data already has its recurring payments
            yield
            return
        task = asyncio.create_task(keep_posting())
        yield
        task.cancel()

    app = FastAPI(title="Expense Tracker API", lifespan=lifespan)

    @app.middleware("http")
    async def protect(request: Request, call_next):
        # Other websites open in the same browser must not reach this data.
        origin = request.headers.get("origin")
        if origin and urlsplit(origin).hostname not in allowed:
            return JSONResponse({"error": "This app does not accept requests from other sites."}, 403)
        length = request.headers.get("content-length", "0")
        if public and "transfer-encoding" in request.headers:  # its size is unknown until it is read
            return JSONResponse({"error": "Send the request with a content length."}, 411)
        if not length.isdecimal() or int(length) > max_body:
            return JSONResponse({"error": f"That file is too large. The limit is {1 if public else 8} MB."}, 413)
        path, visitor = request.url.path, request.cookies.get(COOKIE)
        if public and path.startswith("/api/") and path != "/api/info":
            if not is_visitor(visitor):
                return JSONResponse({"error": "Reload the page to start. The demo needs cookies turned on."}, 400)
            store.use(visitor)
        response = await call_next(request)
        if public and path == "/" and not is_visitor(visitor):
            response.set_cookie(COOKIE, new_visitor(), max_age=7 * 24 * 3600, httponly=True, samesite="lax",
                                secure=request.url.hostname not in LOCAL)
        response.headers["X-Content-Type-Options"] = "nosniff"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(allowed))

    @app.exception_handler(NotFound)
    async def not_found(request, error):
        return JSONResponse({"error": str(error)}, 404)

    @app.exception_handler(sqlite3.OperationalError)
    async def database_problem(request, error):
        full = "full" in str(error)
        return JSONResponse({"error": "There is no space left for more entries." if full
                             else "The data could not be saved. Try again."}, 507 if full else 500)

    @app.exception_handler(ValueError)
    async def bad_value(request, error):
        return JSONResponse({"error": str(error)}, 400)

    @app.exception_handler(RequestValidationError)
    async def bad_request(request, error):
        first = error.errors()[0]
        return JSONResponse({"error": f"{first['loc'][-1]}: {first['msg']}"}, 400)

    @app.get("/api/info")
    def info():
        return {"public": public}

    # --- overview ---
    @app.get("/api/overview")
    def overview(month: str):
        until = (date.today() + timedelta(days=31)).isoformat()
        return {
            "totals": store.totals(month),
            "previous": store.totals(shift_month(month, -1)),
            "advisor": advise(store, month),
            "daily": store.daily(month),
            "previous_daily": store.daily(shift_month(month, -1)),
            "trend": store.trend(month),
            "recent": store.search(month, limit=5)["items"],
            "account": account.status(store, month),
            "upcoming": recurring.upcoming(store, until)[:5],
        }

    @app.get("/api/categories")
    def categories():
        return CATEGORIES

    # --- transactions ---
    @app.get("/api/transactions")
    def search(month: Optional[str] = None, q: str = "", type: Literal["", "income", "expense", "refund", "transfer"] = "",
               category: str = "", limit: int = Query(50, ge=1, le=200),
               offset: int = Query(0, ge=0, le=10**9)):
        return store.search(month, q, type, category, limit, offset)

    @app.post("/api/transactions", status_code=201)
    def add(body: Transaction):
        return store.add(body.model_dump())

    @app.put("/api/transactions/{tx_id}")
    def update(tx_id: int, body: Transaction):
        return store.update(tx_id, body.model_dump())

    @app.delete("/api/transactions/{tx_id}")
    def remove(tx_id: int):
        return store.delete(tx_id)

    @app.post("/api/parse")
    def parse_text(body: Text):
        return parse(store, body.text)

    # --- import and export ---
    @app.post("/api/import/preview")
    def preview(body: Text):
        return read_csv(store, body.text)

    @app.post("/api/import/pdf")
    def preview_pdf(body: Pdf):
        if public:
            raise ValueError("PDF import is turned off in the live demo, so nobody uploads a real bank statement.")
        try:
            data = base64.b64decode(body.file, validate=True)
        except binascii.Error:
            raise ValueError("The file did not arrive in one piece. Try again.") from None
        return read_statement(store, data, body.password)

    @app.post("/api/import")
    def do_import(body: Rows):
        return save_rows(store, body.rows, body.statement and body.statement.model_dump())

    @app.get("/api/export")
    def export(month: Optional[str] = None):
        rows = store.search(month, limit=-1)["items"]  # SQLite reads -1 as "no limit"
        return Response(to_csv(rows), media_type="text/csv", headers={
            "Content-Disposition": f'attachment; filename="expenses-{month or "all"}.csv"'})

    # --- category rules ---
    @app.get("/api/rules")
    def list_rules():
        return rules.list_rules(store)

    @app.post("/api/rules", status_code=201)
    def add_category_rule(body: Rule):
        return rules.add_rule(store, body.model_dump())

    @app.delete("/api/rules/{rule_id}")
    def delete_category_rule(rule_id: int):
        return rules.delete_rule(store, rule_id)

    # --- bank balance ---
    @app.put("/api/balance")
    def set_balance(body: Balance):
        account.set_balance(store, body.amount, body.low)
        return account.status(store, date.today().isoformat()[:7])

    # --- planned payments ---
    @app.get("/api/plans")
    def list_plans():
        return {"plans": plans.list_plans(store), "suggested": plans.suggest(store)}

    @app.post("/api/plans", status_code=201)
    def add_plan(body: Plan):
        return plans.add_plan(store, body.model_dump())

    @app.post("/api/plans/{plan_id}/paid")
    def pay_plan(plan_id: int, body: Paid):
        return plans.mark_paid(store, plan_id, body.transaction_id, body.amount, body.date)

    @app.delete("/api/plans/{plan_id}")
    def delete_plan(plan_id: int):
        return plans.delete_plan(store, plan_id)

    # --- friends ---
    @app.get("/api/friends")
    def list_friends():
        return {"friends": friends.list_friends(store), "suggested": friends.suggest(store)}

    @app.post("/api/friends", status_code=201)
    def record_shared(body: Shared):
        return friends.record(store, body.model_dump())

    @app.post("/api/transactions/{tx_id}/split")
    def split(tx_id: int, body: Split):
        return friends.split(store, tx_id, body.person, body.share)

    @app.post("/api/friends/{action}")
    def change_friend(action: Literal["settle", "track", "untrack"], body: Person):
        return getattr(friends, action)(store, body.name)

    # --- reports ---
    @app.get("/api/reports")
    def report(start: str):
        return reports.yearly(store, start)

    # --- budgets ---
    @app.get("/api/budgets")
    def budgets(month: str):
        report = advise(store, month)
        spent = store.budget_spending(month)
        limits = store.budgets(month)
        return {"overall": report["overall"], "suggested": store.suggest_budgets(month),
                "month_progress": report["month_progress"], "set_aside": report["set_aside"],
                "categories": [next((l for l in report["categories"] if l["category"] == name), None)
                               or {"category": name, "spent": spent.get(name, 0),
                                   "limit": limits.get(name, 0), "remaining": 0,
                                   "percent": None, "status": "none"}
                               for name in CATEGORIES["expense"]]}

    @app.put("/api/budgets")
    def set_budgets(body: Budgets):
        return store.set_budgets(body.month, body.limits)

    # --- recurring payments ---
    @app.get("/api/recurring")
    def list_recurring():
        return recurring.list_rules(store)

    @app.post("/api/recurring", status_code=201)
    def add_rule(body: Recurring):
        return recurring.add_rule(store, body.model_dump())

    @app.patch("/api/recurring/{rule_id}")
    def pause_rule(rule_id: int, body: Active):
        return recurring.set_active(store, rule_id, body.active)

    @app.delete("/api/recurring/{rule_id}")
    def delete_rule(rule_id: int):
        return recurring.delete_rule(store, rule_id)

    # --- goals ---
    @app.get("/api/goals")
    def list_goals():
        return goals.list_goals(store)

    @app.post("/api/goals", status_code=201)
    def add_goal(body: Goal):
        return goals.add_goal(store, body.model_dump())

    @app.post("/api/goals/{goal_id}/money")
    def move_money(goal_id: int, body: Move):
        return goals.move_money(store, goal_id, body.amount, body.withdraw)

    @app.delete("/api/goals/{goal_id}")
    def delete_goal(goal_id: int):
        return goals.delete_goal(store, goal_id)

    # --- live updates ---
    @app.get("/api/events")
    async def events():
        path = store.path

        async def stream():
            # data_version changes whenever another connection saves something,
            # including the console app, so open pages can refresh themselves.
            db = sqlite3.connect(path)
            try:
                seen = None
                while True:
                    version = db.execute("PRAGMA data_version").fetchone()[0]
                    yield "data: changed\n\n" if seen not in (None, version) else ": ping\n\n"
                    seen = version
                    await asyncio.sleep(1)
            finally:
                db.close()
        return StreamingResponse(stream(), media_type="text/event-stream")

    if DIST.is_dir():
        app.mount("/", StaticFiles(directory=DIST, html=True))
    return app
