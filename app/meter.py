"""Counting requests in memory, for questions that come every few seconds. `limit` in app/main.py keeps its counts in the
database, where every question would wait for the one writer SQLite allows. Works because the site is one process; a restart
forgets the counts, which does no harm here."""
import threading
import time


class Meter:
    def __init__(self, maximum, seconds):
        self.maximum, self.seconds = maximum, seconds
        self._lock, self._window, self._hits = threading.Lock(), 0, {}

    def allows(self, who) -> bool:
        """Counts one more of ``who``; False when it is too many for this stretch of time."""
        window = int(time.monotonic() // self.seconds)
        with self._lock:
            if window != self._window:   # everyone starts again, so nothing piles up
                self._window, self._hits = window, {}
            self._hits[who] = self._hits.get(who, 0) + 1
            return self._hits[who] <= self.maximum
