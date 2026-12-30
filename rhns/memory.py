"""Tiered memory: a small active window, with older receipts kept in the archive."""
from collections import deque


class Memory:
    def __init__(self, active_limit=8):
        if active_limit < 1:
            raise ValueError("active_limit must be at least 1")
        self.active_limit = active_limit
        self.active, self.archive = deque(), []

    def add(self, receipt):
        self.active.append(receipt)
        while len(self.active) > self.active_limit:
            self.archive.append(self.active.popleft())

    def recall(self, tool=None):
        """Receipts oldest first, optionally for one tool."""
        return [r for r in (*self.archive, *self.active) if tool is None or r["tool"] == tool]
