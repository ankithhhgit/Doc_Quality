"""In-memory store of inspection results (prototype only).

Limitations, by design: results are lost on restart and are not shared between
multiple worker processes. Production would use a database (SQLite -> Postgres).
A lock is needed because FastAPI runs sync endpoints in a thread pool.
"""
import threading
from collections import OrderedDict

MAX_RESULTS = 500


class ResultStore:
    def __init__(self, max_items: int = MAX_RESULTS):
        self._items: "OrderedDict[str, dict]" = OrderedDict()
        self._lock = threading.Lock()
        self._max = max_items

    def add(self, result: dict) -> None:
        with self._lock:
            self._items[result["id"]] = result
            while len(self._items) > self._max:
                self._items.popitem(last=False)     # evict oldest

    def list(self) -> list[dict]:
        with self._lock:
            return list(reversed(self._items.values()))   # newest first

    def clear(self) -> None:
        with self._lock:
            self._items.clear()


store = ResultStore()
