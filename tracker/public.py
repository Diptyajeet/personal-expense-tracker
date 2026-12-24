"""Public demo mode: every visitor gets a private copy of the sample data, and real data is never opened."""
import re
import secrets
import shutil
import tempfile
import threading
from collections import OrderedDict
from contextvars import ContextVar
from datetime import date
from pathlib import Path

from .demo import demo_store
from .store import Store

COOKIE = "visitor"
MAX_VISITORS = 200
MAX_PAGES = 512  # 2 MB for each visitor's database
_current = ContextVar("visitor_store")


def new_visitor():
    return secrets.token_hex(16)


def is_visitor(token):
    return bool(re.fullmatch(r"[0-9a-f]{32}", token or ""))


class VisitorStores:
    """Used in place of a Store. Each request reaches only the database chosen by `use`."""

    def __init__(self, folder=None, limit=MAX_VISITORS):
        self._folder = Path(folder or tempfile.mkdtemp(prefix="expense-demo-"))
        self._limit = limit
        self._stores = OrderedDict()  # least recently used first
        self._lock = threading.Lock()
        self._sample = None

    def use(self, token):
        with self._lock:
            store = self._stores.pop(token, None) or self._create(token)
            self._stores[token] = store
            while len(self._stores) > self._limit:
                _, old = self._stores.popitem(last=False)
                self._remove(old.path)
        _current.set(store)

    def _create(self, token):
        today = date.today()
        if self._sample is None or self._sample[0] != today:  # sample dates are relative to today
            self._sample = today, demo_store(self._folder / "sample.db", today).path
        path = self._folder / f"{token}.db"
        shutil.copyfile(self._sample[1], path)
        store = Store(path)
        store.max_pages = MAX_PAGES
        return store

    @staticmethod
    def _remove(path):
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass  # still open in a live connection on Windows

    def __getattr__(self, name):
        return getattr(_current.get(), name)
