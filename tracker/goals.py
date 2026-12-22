"""Savings goals. Money put towards a goal is tracked separately and is not an expense."""
from datetime import date

from .money import fmt, to_paise
from .store import NotFound, check_date


def _describe(row, today):
    goal = dict(row)
    left = max(goal["target_paise"] - goal["saved"], 0)
    goal["remaining"] = left
    goal["percent"] = min(goal["saved"] * 100 // goal["target_paise"], 100)
    goal["monthly_needed"] = None
    if goal["target_date"] and left:
        end = date.fromisoformat(goal["target_date"])
        months = max((end.year - today.year) * 12 + end.month - today.month, 1)
        goal["monthly_needed"] = -(-left // months)
    goal["overdue"] = bool(goal["target_date"] and left and goal["target_date"] < today.isoformat())
    return goal


def list_goals(store, today=None):
    with store.connect() as db:
        rows = db.execute("SELECT g.*, COALESCE(SUM(e.amount_paise), 0) AS saved FROM goals g"
                          " LEFT JOIN goal_entries e ON e.goal_id = g.id GROUP BY g.id"
                          " ORDER BY g.target_date IS NULL, g.target_date, g.id").fetchall()
    return [_describe(row, today or date.today()) for row in rows]


def get_goal(store, goal_id):
    for goal in list_goals(store):
        if goal["id"] == goal_id:
            return goal
    raise NotFound(f"There is no goal with ID {goal_id}.")


def add_goal(store, data):
    name = str(data.get("name") or "").strip()
    if not 1 <= len(name) <= 60:
        raise ValueError("Give the goal a name of up to 60 characters.")
    target = to_paise(data.get("target"))
    day = check_date(data["target_date"]) if data.get("target_date") else None
    if day and day <= date.today().isoformat():
        raise ValueError("Choose a target date in the future.")
    with store.connect() as db:
        new_id = db.execute("INSERT INTO goals (name, target_paise, target_date) VALUES (?, ?, ?)",
                            (name, target, day)).lastrowid
    return get_goal(store, new_id)


def move_money(store, goal_id, amount, withdraw=False):
    """Add money to a goal, or take some out."""
    goal = get_goal(store, goal_id)
    paise = to_paise(amount)
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        saved = db.execute("SELECT COALESCE(SUM(amount_paise), 0) FROM goal_entries"
                           " WHERE goal_id = ?", (goal_id,)).fetchone()[0]
        if withdraw and paise > saved:
            raise ValueError(f"You can take out up to {fmt(saved)} from {goal['name']}.")
        db.execute("INSERT INTO goal_entries (goal_id, amount_paise, date) VALUES (?, ?, ?)",
                   (goal_id, -paise if withdraw else paise, date.today().isoformat()))
    return get_goal(store, goal_id)


def delete_goal(store, goal_id):
    goal = get_goal(store, goal_id)
    with store.connect() as db:
        db.execute("DELETE FROM goals WHERE id = ?", (goal_id,))
    return goal
