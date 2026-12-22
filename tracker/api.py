"""The web backend: a JSON API over the tracker, plus the built frontend."""
import asyncio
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

from . import goals, recurring
from .advisor import advise
from .export import to_csv
from .importer import import_csv, read_csv
from .quickadd import parse
from .store import CATEGORIES, NotFound, shift_month

DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
LOCAL = ("localhost", "127.0.0.1")
MAX_BODY = 3 * 1024 * 1024
Amount = Union[str, int, float]


class Transaction(BaseModel):
    type: str
    amount: Amount
    category: str
    date: str
    note: str = ""


class Rule(Transaction):
    frequency: str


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


def create_app(store):
    @asynccontextmanager
    async def lifespan(app):
        async def keep_posting():
            while True:
                await asyncio.to_thread(recurring.post_due, store)
                await asyncio.sleep(600)
        task = asyncio.create_task(keep_posting())
        yield
        task.cancel()

    app = FastAPI(title="Expense Tracker API", lifespan=lifespan)

    @app.middleware("http")
    async def protect(request: Request, call_next):
        # Other websites open in the same browser must not reach this data.
        origin = request.headers.get("origin")
        if origin and urlsplit(origin).hostname not in LOCAL:
            return JSONResponse({"error": "This app only accepts local requests."}, 403)
        length = request.headers.get("content-length", "0")
        if not length.isdecimal() or int(length) > MAX_BODY:
            return JSONResponse({"error": "That file is too large. The limit is 3 MB."}, 413)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(LOCAL))

    @app.exception_handler(NotFound)
    async def not_found(request, error):
        return JSONResponse({"error": str(error)}, 404)

    @app.exception_handler(ValueError)
    async def bad_value(request, error):
        return JSONResponse({"error": str(error)}, 400)

    @app.exception_handler(RequestValidationError)
    async def bad_request(request, error):
        first = error.errors()[0]
        return JSONResponse({"error": f"{first['loc'][-1]}: {first['msg']}"}, 400)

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
            "upcoming": recurring.upcoming(store, until)[:5],
        }

    @app.get("/api/categories")
    def categories():
        return CATEGORIES

    # --- transactions ---
    @app.get("/api/transactions")
    def search(month: Optional[str] = None, q: str = "", type: Literal["", "income", "expense"] = "",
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

    @app.post("/api/import")
    def do_import(body: Text):
        return import_csv(store, body.text)

    @app.get("/api/export")
    def export(month: Optional[str] = None):
        rows = store.search(month, limit=-1)["items"]  # SQLite reads -1 as "no limit"
        return Response(to_csv(rows), media_type="text/csv", headers={
            "Content-Disposition": f'attachment; filename="expenses-{month or "all"}.csv"'})

    # --- budgets ---
    @app.get("/api/budgets")
    def budgets(month: str):
        report = advise(store, month)
        spent = store.spending(month)
        limits = store.budgets(month)
        return {"overall": report["overall"], "suggested": store.suggest_budgets(month),
                "month_progress": report["month_progress"],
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
    def rules():
        return recurring.list_rules(store)

    @app.post("/api/recurring", status_code=201)
    def add_rule(body: Rule):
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
        async def stream():
            # data_version changes whenever another connection saves something,
            # including the console app, so open pages can refresh themselves.
            db = sqlite3.connect(store.path)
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
