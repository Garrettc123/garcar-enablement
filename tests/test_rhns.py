import os
import sqlite3
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from enablement import EnablementKernel, run_enablement
from rhns import (Authority, Kernel, Ledger, Memory, Planner, Policy, PreconditionError,
                  Tool, ToolProxy, Verifier)


def kernel(tool, calls=None, prohibited=()):
    proxy = ToolProxy()
    proxy.register(tool)
    planner = Planner(lambda s: [{"tool": tool.name, "args": {}}], lambda s: len(s) == 1)
    ledger = Ledger()
    return ledger, Kernel(ledger, Memory(), Policy(prohibited=prohibited), proxy, planner,
                          Verifier([("ledger_ok", lambda r: ledger.verify())]))


class LedgerTests(unittest.TestCase):
    def test_survives_reopening_and_detects_edits_and_gaps(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "l.sqlite3")
            first = Ledger(path)
            for i in range(5):
                first.append("step", {"i": i})
            tip = first._last()
            first.close()
            again = Ledger(path)
            self.assertTrue(again.verify())
            self.assertEqual(again._last(), tip)
            for damage in ("UPDATE ledger SET body='{\"i\":9}' WHERE seq=2",
                           "UPDATE ledger SET at=1 WHERE seq=3",
                           "UPDATE ledger SET kind='other' WHERE seq=1",
                           "DELETE FROM ledger WHERE seq=4"):
                with self.subTest(damage):
                    db = sqlite3.connect(path)
                    copy = os.path.join(folder, "copy.sqlite3")
                    target = sqlite3.connect(copy)
                    db.backup(target)
                    target.execute(damage)
                    target.commit()
                    target.close()
                    db.close()
                    damaged = Ledger(copy)
                    self.assertFalse(damaged.verify())
                    damaged.close()
                    os.remove(copy)
            again.close()

    def test_two_connections_to_one_file_keep_one_chain(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "l.sqlite3")
            ledgers = [Ledger(path) for _ in range(4)]
            threads = [threading.Thread(target=lambda l=l: [l.append("x", {}) for _ in range(25)])
                       for l in ledgers]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            self.assertTrue(ledgers[0].verify())
            self.assertEqual(len(ledgers[0].entries()), 100)
            for l in ledgers:
                l.close()


class PolicyTests(unittest.TestCase):
    def test_money_and_outside_contact_need_approval_by_default(self):
        policy = Policy(prohibited={"purchase"})
        self.assertEqual(policy.decide("a", Authority.READ), "allow")
        self.assertEqual(policy.decide("a", Authority.REVERSIBLE), "allow")
        self.assertEqual(policy.decide("a", Authority.EXTERNAL), "needs_approval")
        self.assertEqual(policy.decide("a", Authority.FINANCIAL), "needs_approval")
        self.assertEqual(policy.decide("purchase", Authority.READ), "deny")
        self.assertEqual(policy.decide("a", "READ"), "deny")


class KernelTests(unittest.TestCase):
    def test_gated_tool_runs_only_when_approved_and_never_when_prohibited(self):
        ran = []
        tool = Tool("send", lambda: ran.append(1), Authority.EXTERNAL)
        self.assertEqual(kernel(tool)[1].run("t")["status"], "awaiting_approval")
        self.assertEqual(ran, [])
        self.assertEqual(kernel(tool)[1].run("t", {"send"})["status"], "verified")
        self.assertEqual(ran, [1])
        self.assertEqual(kernel(tool, prohibited={"send"})[1].run("t", {"send"})["status"], "blocked")
        self.assertEqual(ran, [1])

    def test_missing_arguments_block_before_the_tool_runs(self):
        ran = []
        ledger, k = kernel(Tool("note", lambda text: ran.append(text), Authority.READ, ("text",)))
        self.assertEqual(k.run("t")["status"], "blocked")
        self.assertEqual(ran, [])
        self.assertEqual([e["kind"] for e in ledger.entries()], ["plan", "blocked"])


class ToolProxyTests(unittest.TestCase):
    def test_same_key_runs_once_and_cannot_be_reused_for_another_call(self):
        ran, proxy = [], ToolProxy()
        proxy.register(Tool("add", lambda n: ran.append(n), Authority.READ, ("n",)))
        self.assertFalse(proxy.call("add", {"n": 1}, "k")["replayed"])
        self.assertTrue(proxy.call("add", {"n": 1}, "k")["replayed"])
        self.assertEqual(ran, [1])
        with self.assertRaises(PreconditionError):
            proxy.call("add", {"n": 2}, "k")
        with self.assertRaises(PreconditionError):
            proxy.call("add", {"n": 1, "extra": 1}, "k2")


class VerifierTests(unittest.TestCase):
    def test_a_check_that_raises_or_returns_truthy_junk_fails(self):
        self.assertFalse(Verifier([("boom", lambda r: 1 / 0)]).run([])[0])
        self.assertFalse(Verifier([("junk", lambda r: "yes")]).run([])[0])
        self.assertTrue(Verifier([("ok", lambda r: True)]).run([])[0])
        with self.assertRaises(ValueError):
            Verifier([])


class EndToEndTests(unittest.TestCase):
    def test_enablement_run_is_verified_and_its_proof_is_the_ledger_tip(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "run.sqlite3")
            result = run_enablement("all", ledger_path=path)
            self.assertEqual(result["status"], "verified")
            ledger = Ledger(path)
            self.assertTrue(ledger.verify())
            self.assertEqual(result["proof_hash"], ledger._last())
            self.assertEqual(ledger.entries()[-1]["kind"], "verify")
            ledger.close()

    def test_status(self):
        status = EnablementKernel().status()
        self.assertTrue(status["ledger_ok"])
        self.assertEqual(status["policy_max"], "REVERSIBLE")


if __name__ == "__main__":
    unittest.main()
