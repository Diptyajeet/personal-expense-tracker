"""Category rules: decide once how a payee is filed, for old entries and new ones."""
from .store import CATEGORIES, FRIENDS, NotFound, flow_of


def squash(text):
    """Bank statements break names across lines, so spaces are ignored when matching."""
    return "".join(str(text).casefold().split())


def list_rules(store):
    with store.connect() as db:
        return [dict(row) for row in db.execute("SELECT * FROM rules ORDER BY text, flow")]


def match(store, flow, *texts, rules=None):
    """The most specific rule found in any of the texts, or None."""
    texts = [squash(text) for text in texts]
    found = [rule for rule in (list_rules(store) if rules is None else rules)
             if rule["flow"] == flow and any(squash(rule["text"]) in text for text in texts)]
    return max(found, key=lambda rule: len(squash(rule["text"])), default=None)


def add_rule(store, data, update_old=True):
    """Save a rule, replacing one for the same text. Returns it with the number of entries changed."""
    text = " ".join(str(data.get("text") or "").split())
    kind, category = data.get("type"), data.get("category")
    rename = " ".join(str(data.get("rename") or "").split())[:60]
    if not 3 <= len(squash(text)) <= 60:
        raise ValueError("Enter 3 to 60 characters of the name to look for.")
    if category not in CATEGORIES.get(kind, ()):
        raise ValueError("Choose a category for the rule.")
    flow = flow_of(kind)
    changed = 0
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        same = [row["id"] for row in db.execute("SELECT * FROM rules WHERE flow = ?", (flow,))
                if squash(row["text"]) == squash(text)]
        db.executemany("DELETE FROM rules WHERE id = ?", [(i,) for i in same])
        new_id = db.execute("INSERT INTO rules (text, flow, type, category, rename)"
                            " VALUES (?, ?, ?, ?, ?)", (text, flow, kind, category, rename)).lastrowid
        if update_old:
            for row in db.execute("SELECT * FROM transactions").fetchall():
                # Refunds and splits were set by hand, so a general rule leaves them alone.
                if flow_of(row["type"]) != flow or row["type"] == "refund" or row["split_id"] \
                        or squash(text) not in squash(row["note"]):
                    continue
                note = rename or row["note"]
                person = (row["person"] or note[:60]) if category == FRIENDS else ""
                new = (kind, category, note, person)
                if new != (row["type"], row["category"], row["note"], row["person"]):
                    db.execute("UPDATE transactions SET type = ?, category = ?, note = ?, person = ?"
                               " WHERE id = ?", (*new, row["id"]))
                    changed += 1
    return {"id": new_id, "text": text, "flow": flow, "type": kind, "category": category,
            "rename": rename, "changed": changed}


def delete_rule(store, rule_id):
    """Remove a rule. Entries it already filed stay as they are."""
    with store.connect() as db:
        if not db.execute("DELETE FROM rules WHERE id = ?", (rule_id,)).rowcount:
            raise NotFound(f"There is no rule with ID {rule_id}.")
    return {"deleted": rule_id}
