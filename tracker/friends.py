"""Shared costs. Only your own share counts as spending; the rest is a transfer to a friend.

A friend's balance is what you paid for them, less what they paid for you or sent back.
"""
from datetime import date

from . import rules
from .money import to_paise
from .store import FRIENDS, SIGNED, NotFound, clean_transaction


def _person(name):
    name = " ".join(str(name or "").split())
    if not 1 <= len(name) <= 60:
        raise ValueError("Enter the friend's name, up to 60 characters.")
    return name


def list_friends(store):
    """Balances in paise: positive means they owe you."""
    with store.connect() as db:
        settled = {row["person"]: row["paise"] for row in db.execute("SELECT * FROM settled")}
        rows = db.execute(f"SELECT person, -SUM({SIGNED}) AS total, MAX(date) AS last,"
                          " COUNT(*) AS count FROM transactions WHERE category = ? AND person != ''"
                          " GROUP BY person", (FRIENDS,)).fetchall()
    friends = [{"name": row["person"], "balance": row["total"] - settled.get(row["person"], 0),
                "last": row["last"], "count": row["count"]} for row in rows]
    return sorted(friends, key=lambda f: (-abs(f["balance"]), f["name"]))


def known_name(store, name):
    """Use the spelling already saved, so 'asha' and 'Asha' are one person."""
    name = _person(name)
    return next((f["name"] for f in list_friends(store) if f["name"].casefold() == name.casefold()), name)


def _insert(db, values, split_id=None):
    return db.execute("INSERT INTO transactions (type, amount_paise, category, note, date, person,"
                      " split_id) VALUES (?, ?, ?, ?, ?, ?, ?)", (*values, split_id)).lastrowid


def record(store, data):
    """Record one of four things: split, owed (they paid for you), received or paid."""
    action, person = data.get("action"), known_name(store, data.get("person"))
    base = {"date": data.get("date") or date.today().isoformat(), "note": data.get("note"),
            "person": person}

    def entry(kind, category, amount):
        return clean_transaction({**base, "type": kind, "category": category, "amount": amount})

    if action in ("received", "paid"):
        base["note"] = base["note"] or person
        values = entry("transfer_in" if action == "received" else "transfer_out", FRIENDS,
                       data.get("amount"))
        with store.connect() as db:
            _insert(db, values)
    elif action == "owed":  # nothing left your bank, so the two parts cancel out
        mine = entry("expense", data.get("category"), data.get("amount"))
        theirs = entry("transfer_in", FRIENDS, data.get("amount"))
        with store.connect() as db:
            first = _insert(db, mine)
            db.execute("UPDATE transactions SET split_id = id WHERE id = ?", (first,))
            _insert(db, theirs, first)
    elif action == "split":
        total = entry("expense", data.get("category"), data.get("amount"))
        if to_paise(data.get("share")) > total[1]:
            raise ValueError("Their share cannot be more than the whole amount.")
        with store.connect() as db:
            new_id = _insert(db, total)
        split(store, new_id, person, data.get("share"))
    else:
        raise ValueError("Choose what happened.")
    return list_friends(store)


def split(store, tx_id, person, share):
    """Move a friend's share out of an expense you already recorded."""
    row, person, paise = store.get(tx_id), known_name(store, person), to_paise(share)
    if row["type"] != "expense":
        raise ValueError("Only an expense can be split.")
    if tx_id in store.planned_ids():
        raise ValueError("This expense is linked to a planned payment, so it cannot be split.")
    if paise > row["amount_paise"]:
        raise ValueError("Their share cannot be more than the whole amount.")
    with store.connect() as db:
        if paise == row["amount_paise"]:
            db.execute("UPDATE transactions SET type = 'transfer_out', category = ?, person = ?"
                       " WHERE id = ?", (FRIENDS, person, tx_id))
        else:
            group = row["split_id"] or tx_id
            db.execute("UPDATE transactions SET amount_paise = amount_paise - ?, split_id = ?"
                       " WHERE id = ?", (paise, group, tx_id))
            _insert(db, ("transfer_out", paise, FRIENDS, row["note"] or row["category"],
                         row["date"], person), group)
    return list_friends(store)


def settle(store, name):
    """Start again from zero, for example after settling in cash."""
    friend = next((f for f in list_friends(store) if f["name"] == name), None)
    if friend is None:
        raise NotFound(f"There is no friend called {name}.")
    with store.connect() as db:
        db.execute("INSERT INTO settled VALUES (?, ?) ON CONFLICT (person)"
                   " DO UPDATE SET paise = paise + excluded.paise", (name, friend["balance"]))
    return {"name": name, "settled": friend["balance"]}


def suggest(store):
    """People in 'Other' whom you have both paid and been paid by."""
    with store.connect() as db:
        rows = db.execute("SELECT MIN(note) AS name,"
                          " SUM(CASE type WHEN 'expense' THEN amount_paise ELSE 0 END) AS sent,"
                          " SUM(CASE type WHEN 'income' THEN amount_paise ELSE 0 END) AS received,"
                          " COUNT(*) AS count FROM transactions WHERE category = 'Other' AND note != ''"
                          " AND type IN ('income', 'expense') GROUP BY LOWER(note)"
                          " HAVING sent > 0 AND received > 0 ORDER BY count DESC").fetchall()
    return [dict(row) for row in rows]


def track(store, name):
    """Treat every payment to and from this person as shared money, now and in later imports."""
    name = _person(name)
    changed = sum(rules.add_rule(store, {"text": name, "type": kind, "category": FRIENDS,
                                         "rename": ""})["changed"]
                  for kind in ("transfer_out", "transfer_in"))
    return {"name": name, "changed": changed}


def untrack(store, name):
    """Undo track(). Payments go back to Other; split payments stay as they are."""
    with store.connect() as db:
        for kind, was in (("expense", "transfer_out"), ("income", "transfer_in")):
            db.execute("UPDATE transactions SET type = ?, category = 'Other', person = ''"
                       " WHERE type = ? AND category = ? AND person = ? AND split_id IS NULL",
                       (kind, was, FRIENDS, name))
        db.execute("DELETE FROM rules WHERE category = ? AND LOWER(text) = LOWER(?)", (FRIENDS, name))
        db.execute("DELETE FROM settled WHERE person = ?", (name,))
    return {"name": name}
