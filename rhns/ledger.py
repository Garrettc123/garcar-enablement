"""Hash-chained SQLite ledger. Each entry commits to the one before it."""
import hashlib
import json
import sqlite3
import threading
import time

GENESIS = "0" * 64


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


class Ledger:
    def __init__(self, path=":memory:", clock=time.time):
        self.path, self.clock = str(path), clock
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.path, timeout=10, isolation_level=None, check_same_thread=False)
        self._db.execute("""CREATE TABLE IF NOT EXISTS ledger (
            seq INTEGER PRIMARY KEY, at REAL NOT NULL, kind TEXT NOT NULL, body TEXT NOT NULL,
            previous_hash TEXT NOT NULL, entry_hash TEXT NOT NULL)""")

    @staticmethod
    def _hash(previous, seq, at, kind, body):
        return hashlib.sha256((previous + "\n" + canonical([seq, at, kind, body])).encode()).hexdigest()

    def _tip(self):
        return self._db.execute(
            "SELECT seq, entry_hash FROM ledger ORDER BY seq DESC LIMIT 1").fetchone() or (0, GENESIS)

    def append(self, kind, body):
        # Normalise first, so what is hashed is exactly what is stored.
        text = canonical(body)
        with self._lock:
            # The write lock is taken before reading the tip, so two processes
            # sharing a file cannot both extend the same entry.
            self._db.execute("BEGIN IMMEDIATE")
            try:
                seq, previous = self._tip()
                seq, at = seq + 1, float(self.clock())
                digest = self._hash(previous, seq, at, kind, text)
                self._db.execute("INSERT INTO ledger VALUES (?,?,?,?,?,?)",
                                 (seq, at, kind, text, previous, digest))
                self._db.execute("COMMIT")
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
        return digest

    def verify(self):
        previous = GENESIS
        with self._lock:
            rows = self._db.execute("SELECT seq, at, kind, body, previous_hash, entry_hash"
                                    " FROM ledger ORDER BY seq").fetchall()
        for n, (seq, at, kind, body, stored_previous, digest) in enumerate(rows, 1):
            if (seq != n or stored_previous != previous
                    or self._hash(previous, seq, at, kind, body) != digest):
                return False
            previous = digest
        return True

    def entries(self):
        with self._lock:
            rows = self._db.execute("SELECT seq, at, kind, body, entry_hash FROM ledger ORDER BY seq").fetchall()
        return [{"seq": s, "at": a, "kind": k, "body": json.loads(b), "hash": h} for s, a, k, b, h in rows]

    def _last(self):
        """Hash of the newest entry: the run's proof hash."""
        with self._lock:
            return self._tip()[1]

    def close(self):
        self._db.close()
