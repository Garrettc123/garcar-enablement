"""Named checks over a run's receipts. A check that raises counts as failed."""


class Verifier:
    def __init__(self, checks):
        self.checks = list(checks)
        if not self.checks:
            raise ValueError("a verifier with no checks would pass everything")

    def run(self, receipts):
        detail = {}
        for name, check in self.checks:
            try:
                detail[name] = check(receipts) is True
            except Exception as error:
                detail[name] = f"{type(error).__name__}: {error}"
        return all(result is True for result in detail.values()), detail
