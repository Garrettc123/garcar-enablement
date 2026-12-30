"""Authority levels, and the rule for what may run without a person approving it."""
from enum import IntEnum


class Authority(IntEnum):
    READ = 0
    REVERSIBLE = 1
    EXTERNAL = 2
    FINANCIAL = 3


class Policy:
    def __init__(self, max_autonomous=Authority.REVERSIBLE, prohibited=()):
        self.max_autonomous = Authority(max_autonomous)
        self.prohibited = frozenset(prohibited)

    def decide(self, name, authority):
        """"deny", "needs_approval" or "allow". Approval never lifts a denial."""
        if name in self.prohibited or not isinstance(authority, Authority):
            return "deny"
        return "allow" if authority <= self.max_autonomous else "needs_approval"
