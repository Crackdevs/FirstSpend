"""Offline tests of the order journal, independent verification and buyer sessions."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier, Event
import hashlib
import json
import time
import unittest
from unittest.mock import patch

from server import ClientError, Pending, Service, public_origin


ENV = {"shop": "Cedar", "issuer": "DEMO issuer"}
CLAIM = "00000000" + "f" * 64


def receipt(txid, paid=True):
    return dict(hash=txid, success=paid, claimAvailable=not paid, ledger=12345,
                cost="0.12" if paid else "0.00", shopTokens="35.00" if paid else "0.00")


class FakeEngine:
    def __init__(self, public, funded=False, total="50.00", external=False):
        self.public, self.funded, self.total, self.external = public, funded, total, external
        self.starts = self.drafts = self.sends = 0
        self.outcome = "paid"
        self.started, self.release = Event(), Event()

    def setup(self):
        self.starts += 1
        return dict(ENV, buyer=self.public, funded=self.funded, total=self.total,
                    external=self.external, claim=None if self.external else CLAIM)

    def attach(self, claim):
        return dict(self.setup(), claim=claim)

    def prepare(self, order, cap):
        self.drafts += 1
        request = f"{self.public}-{order['id']}-{self.drafts}-{cap}"
        self.digest = hashlib.sha256(request.encode()).hexdigest()
        return dict(hash=self.digest, expires=int(time.time()) + 300, xdr="UNSIGNED",
                    cost="0.12" if cap else "0.00")

    def clear_unapplied(self, hashes):
        self.cleared = hashes

    def submit(self, signature, *, before_broadcast=None):
        if self.outcome == "crash":
            raise RuntimeError("Interrupted before broadcast")
        if before_broadcast:
            before_broadcast()
        self.sends += 1
        if self.outcome == "invalid":
            raise ValueError("Declined before inclusion")
        if self.outcome == "pending":
            raise Pending()
        if self.outcome == "wait":
            self.started.set()
            if not self.release.wait(timeout=5):
                raise RuntimeError("Test did not release submission")
        return receipt(self.digest, self.outcome != "rejected")


class ServiceTests(unittest.TestCase):
    KEY = "a" * 64
    OTHER = "b" * 64
    MERCHANT = "c" * 64
    START = {"publicKey": "1" * 64, "funded": False, "total": "50.00", "external": False}
    PLAN = {"cap": "0.15"}
    SIG = "ab" * 64

    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name, "test.sqlite3")
        self.lookups = 0
        self.outcome = "paid"
        self.make_service()
        self.uid = self.issue()["id"]
        self.info = self.call("start", **self.START)
        self.engine = self.service.sessions[self.KEY].engine

    def make_service(self, env=ENV):
        self.service = Service(FakeEngine, self.path, lambda: env, self.inspect)
        self.addCleanup(self.service.book.close)

    def inspect(self, order, info, draft, cap):
        self.lookups += 1
        self.checked = order, info, draft, cap
        if self.outcome == "pending":
            raise Pending()
        digest = "f" * 64 if self.outcome == "wrong" else draft["hash"]
        return receipt(digest, self.outcome != "rejected")

    def issue(self, value="35.00"):
        return self.service.dispatch("issue", {"merchant": self.MERCHANT, "amount": value})

    def call(self, action, **payload):
        return self.service.dispatch(action, {"id": self.uid, "key": self.KEY, **payload})

    def assert_error(self, status, action, **payload):
        with self.assertRaises(ClientError) as raised:
            self.call(action, **payload)
        self.assertEqual(raised.exception.status, status)

    def signed(self, **changes):
        draft = self.call("prepare", **{**self.PLAN, **changes})
        return {"hash": draft["hash"], "signature": self.SIG}

    def test_idempotent_setup_prepare_submit_and_reconcile(self):
        self.assertEqual(self.info, self.call("start", **self.START))
        payment = self.signed()
        self.assertEqual(payment, self.signed())
        self.assert_error(409, "reconcile", hash=payment["hash"])
        result = self.call("submit", **payment)
        self.assertEqual(result["invoice"], "35.00")
        self.assertEqual(result, self.call("submit", **payment))
        self.assertEqual(result, self.call("reconcile", hash=payment["hash"]))
        self.assert_error(409, "prepare", **self.PLAN)
        e = self.engine
        self.assertEqual((e.starts, e.drafts, e.sends, self.lookups), (1, 1, 1, 0))

    def test_concurrent_approvals_submit_once_and_leave_other_orders_free(self):
        payment = self.signed()
        second = self.issue()["id"]
        self.engine.outcome = "wait"
        ready = Barrier(5)

        def checkout():
            ready.wait(timeout=5)
            return self.call("submit", **payment)

        with ThreadPoolExecutor(max_workers=5) as pool:
            results = [pool.submit(checkout) for _ in range(4)]
            try:
                ready.wait(timeout=5)
                self.assertTrue(self.engine.started.wait(timeout=5))
                other = pool.submit(self.call, "start", key=self.OTHER, id=second, **self.START)
                self.assertEqual(other.result(timeout=3)["buyer"], self.START["publicKey"])
            finally:
                self.engine.release.set()
            receipts = [item.result(timeout=5) for item in results]
        self.assertTrue(all(item == receipts[0] for item in receipts))
        self.assertEqual(self.engine.sends, 1)
        self.assertEqual(self.lookups, 0)

    def test_concurrent_distinct_buyers_cannot_double_pay_one_invoice(self):
        self.call("start", key=self.OTHER, **dict(self.START, publicKey="2"*64))
        first, second = self.signed(), self.signed(key=self.OTHER)
        self.engine.outcome = "wait"
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(self.call, "submit", **first)
            try:
                self.assertTrue(self.engine.started.wait(timeout=5))
                self.assertEqual(self.call("order")["pendingHash"], first["hash"])
                self.assert_error(409, "submit", key=self.OTHER, **second)
            finally:
                self.engine.release.set()
            self.assertTrue(future.result(timeout=5)["success"])
        self.assert_error(409, "submit", key=self.OTHER, **second)
        self.assertEqual(self.service.sessions[self.OTHER].engine.sends, 0)

    def test_new_limit_invalidates_previous_quote(self):
        original = self.signed(cap="0.10")
        replacement = self.signed()
        self.assertNotEqual(original, replacement)
        self.assert_error(409, "submit", **original)
        self.assertEqual(self.engine.sends, 0)
        self.assertEqual(self.call("submit", **replacement)["cap"], "0.15")

    def test_pre_inclusion_failure_requires_a_fresh_quote(self):
        original = self.signed()
        self.engine.outcome = "invalid"
        with self.assertRaisesRegex(ValueError, "Declined"):
            self.call("submit", **original)
        self.assert_error(409, "submit", **original)
        current = self.signed()
        self.assertNotEqual(current, original)
        self.engine.outcome = "paid"
        self.assertTrue(self.call("submit", **current)["success"])
        self.assertEqual((self.engine.drafts, self.engine.sends), (2, 2))

    def test_ledger_rollback_visible_to_merchant_and_retry_preserves_history(self):
        first = self.signed(cap="0.10")
        self.engine.outcome = "rejected"
        rejection = self.call("submit", **first)
        self.assertTrue(rejection["claimAvailable"])
        self.assertEqual((rejection["cost"], rejection["quotedCost"]), ("0.00", "0.12"))
        listing = self.call("orders", merchant=self.MERCHANT)["orders"]
        self.assertEqual(listing[0]["status"], "open")
        self.assertEqual(listing[0]["attempts"], [rejection])
        second = self.signed()
        self.assertEqual(rejection, self.call("submit", **first))
        self.engine.outcome = "paid"
        paid = self.call("submit", **second)
        self.assertTrue(paid["success"])
        self.assertEqual([rejection, paid], self.call("order")["attempts"])
        self.assertEqual(rejection, self.call("reconcile", hash=first["hash"]))
        self.assertEqual(self.engine.sends, 2)

    def test_pending_reconciles_by_hash_even_after_quote_expiry(self):
        payment = self.signed()
        self.engine.outcome = self.outcome = "pending"
        with self.assertRaises(Pending):
            self.call("submit", **payment)
        self.assert_error(409, "prepare", **self.PLAN)
        self.assert_error(409, "reconcile", hash="9" * 64)
        with self.assertRaises(Pending):
            self.call("submit", **payment)
        self.outcome = "wrong"
        with self.assertRaises(Pending):
            self.call("reconcile", hash=payment["hash"])
        self.outcome = "paid"
        with patch("server.time.time", return_value=time.time() + 400):
            paid = self.call("reconcile", hash=payment["hash"])
        self.assertEqual(paid["hash"], payment["hash"])
        self.assertEqual((self.engine.sends, self.lookups), (1, 3))

    def test_pending_recovers_after_restart_and_old_issuer_expires(self):
        payment = self.signed()
        other = self.issue()
        self.engine.outcome = "pending"
        with self.assertRaises(Pending):
            self.call("submit", **payment)
        self.service.book.close()
        self.make_service(dict(ENV, issuer="rotated"))
        self.assertEqual(self.call("order", id=other["id"])["status"], "expired")
        self.assertEqual(self.call("order")["status"], "pending")
        self.assert_error(409, "start", **self.START)
        result = self.service.dispatch("reconcile", {"id": self.uid, "hash": payment["hash"]})
        self.assertTrue(result["success"])
        self.assertEqual(self.call("order")["status"], "paid")
        self.assertEqual(self.call("submit", **payment), result)
        order, info, draft, cap = self.checked
        self.assertEqual((order["issuer"], info, draft["hash"], cap),
                         (ENV["issuer"], self.info, payment["hash"], "0.15"))
        self.assertEqual((self.engine.sends, self.lookups), (1, 1))

    def test_restart_cancels_unsent_reservation_and_blocks_stale_worker(self):
        payment = self.signed()
        self.engine.outcome = "crash"
        with self.assertRaisesRegex(RuntimeError, "Interrupted"):
            self.call("submit", **payment)
        self.assertEqual(self.engine.sends, 0)
        self.assertEqual(self.call("order")["pendingHash"], payment["hash"])
        self.assertTrue(self.call("verify", hash=payment["hash"])["pending"])
        self.assertEqual(self.lookups, 0)
        old = self.service.book
        self.make_service()
        digest = payment["hash"]
        with self.assertRaisesRegex(ClientError, "interrupted"):
            old.authorize_broadcast(digest)
        order = self.call("order")
        self.assertEqual((order["status"], order["pendingHash"], order["attempts"]), ("open", None, []))
        self.assertEqual(order["notSubmitted"], [digest])
        cancelled = dict(notSubmitted=True, orderId=self.uid, hash=digest, proofLedger=None)
        self.assertEqual(self.call("submit", **payment), cancelled)
        self.assert_error(409, "submit", key=self.OTHER, **payment)
        for action in ("reconcile", "verify"):
            self.assertEqual(self.call(action, hash=digest), cancelled)
        self.assertEqual(self.lookups, 0)
        self.call("start", key=self.OTHER, **dict(self.START, publicKey="2" * 64))
        replacement = self.signed(key=self.OTHER)
        self.assertTrue(self.call("submit", key=self.OTHER, **replacement)["success"])
        self.assertEqual(self.call("order")["status"], "paid")
        self.assertEqual(self.call("reconcile", hash=digest), cancelled)

    def test_expired_broadcast_needs_positive_proof_to_unlock(self):
        payment = self.signed()
        self.engine.outcome = self.outcome = "pending"
        with self.assertRaises(Pending):
            self.call("submit", **payment)
        digest = payment["hash"]
        with patch("recovery.unapplied_ledger", return_value=None) as proof:
            with self.assertRaises(Pending):
                self.call("reconcile", hash=digest)
            proof.assert_not_called()
            with patch("server.time.time", return_value=time.time() + 400):
                with self.assertRaises(Pending):
                    self.call("reconcile", hash=digest)
                self.assertEqual(self.call("order")["pendingHash"], digest)
                self.assert_error(409, "prepare", **self.PLAN)
                proof.return_value = 12345
                result = self.call("reconcile", hash=digest)
        self.assertEqual(result, dict(notSubmitted=True, orderId=self.uid, hash=digest, proofLedger=12345))
        self.assertEqual(self.call("order")["status"], "open")
        self.assertEqual(self.call("order")["attempts"], [])
        self.assertNotEqual(payment, self.signed())
        self.assertEqual(self.engine.cleared, [digest])
        self.assertEqual(self.engine.sends, 1)

    def test_legacy_pending_never_auto_unlocked_at_restart(self):
        payment = self.signed()
        session = self.service.sessions[self.KEY]
        context = dict(info=session.info, prepared=session.draft, cap=session.cap)
        self.service.book.reserve(self.call("order"), self.KEY, context)
        self.service.book.close()
        self.make_service()
        self.assertEqual(self.call("order")["pendingHash"], payment["hash"])
        self.assertTrue(self.call("reconcile", hash=payment["hash"])["success"])

    def test_identically_priced_orders_verify_separately_after_restart(self):
        other = self.issue("35")
        self.assertNotEqual(self.uid, other["id"])
        self.assertEqual(other["amount"], "35.00")
        first = self.signed()
        result = self.call("submit", **first)
        self.service.book.close()
        self.make_service()
        self.assertEqual(self.call("verify", hash=first["hash"]), result)
        self.assertEqual(self.lookups, 1)
        self.assert_error(409, "verify", id=other["id"], hash=first["hash"])
        items = self.call("orders", merchant=self.MERCHANT)["orders"]
        self.assertEqual([(r["id"], r["status"]) for r in items], [(other["id"], "open"), (self.uid, "paid")])
        self.assertEqual(self.call("orders", merchant=self.OTHER), {"orders": []})
        self.assertNotIn("UNSIGNED", json.dumps(items))
        on_disk = self.path.read_bytes()
        for secret in (self.SIG, self.KEY, self.MERCHANT):
            self.assertNotIn(secret.encode("ascii"), on_disk)

    def test_expired_quote_invoice_and_idle_session(self):
        payment = self.signed()
        now = time.time()
        with patch("server.time.time", return_value=now + 400):
            self.assert_error(409, "submit", **payment)
            self.assertNotEqual(payment, self.signed())
        with patch("server.time.time", return_value=now + 3601):
            self.assertEqual(self.call("order")["status"], "expired")
            self.assert_error(410, "prepare", **self.PLAN)
        self.assertEqual(self.engine.sends, 0)
        with patch("server.time.monotonic", return_value=time.monotonic() + 3601):
            self.assert_error(410, "prepare", **self.PLAN)

    def test_cross_session_isolation_and_buyer_binding(self):
        self.assert_error(409, "start", **dict(self.START, publicKey="2" * 64))
        self.assert_error(409, "start", **dict(self.START, funded=True))
        self.assert_error(410, "prepare", key=self.OTHER, **self.PLAN)
        self.call("start", key=self.OTHER, **dict(self.START, publicKey="2" * 64, funded=True))
        current = self.signed()
        second = self.signed(key=self.OTHER, cap=None)
        self.assert_error(409, "submit", key=self.OTHER, **current)
        self.assert_error(409, "reconcile", hash=second["hash"])
        self.assert_error(409, "prepare", id=self.issue()["id"], **self.PLAN)
        self.call("submit", **current)
        self.assert_error(409, "submit", key=self.OTHER, **current)
        self.assertEqual(self.service.sessions[self.OTHER].engine.sends, 0)

    def test_external_claim_attach_and_exact_small_payment(self):
        uid = self.issue("1.04")["id"]
        request = {"id": uid, "key": self.OTHER}
        info = self.call("start", **request, **dict(self.START, total="1.04", external=True))
        self.assertIsNone(info["claim"])
        self.assert_error(409, "prepare", **request, cap=None)
        self.assert_error(400, "attach", **request, claim="invalid")
        self.assertEqual(self.call("attach", **request, claim=CLAIM)["claim"], CLAIM)
        self.assert_error(409, "attach", **request, claim="00000000" + "b"*64)
        self.assert_error(400, "prepare", **request, cap="0.10")
        self.assertTrue(self.call("prepare", **request, cap=None)["hash"])

    def test_small_payment_limit_is_bounded_by_available_change(self):
        request = {"id": self.issue("0.92")["id"], "key": self.OTHER}
        self.call("start", **request, **dict(self.START, total="1.04"))
        self.assert_error(400, "prepare", **request, cap="0.15")
        draft = self.call("prepare", **request, cap="0.12")
        self.assertEqual(draft["cost"], "0.12")
        self.assertEqual(self.service.sessions[self.OTHER].cap, "0.12")

    def test_bad_inputs_and_mutation_attempts_do_not_reach_engine(self):
        self.assert_error(404, "other")
        self.assert_error(400, "start", key="not-a-session", **self.START)
        for invalid in (dict(publicKey=None), dict(funded=1), dict(total="34"), dict(existing=1),
                        dict(existing=True, funded=True)):
            self.assert_error(400, "start", key=self.OTHER, **dict(self.START, **invalid))
        for value in [None, "NaN", "1e2", "1.111", "0", "51", 35]:
            self.assert_error(400, "issue", merchant=self.MERCHANT, amount=value)
        for field in ["amount", "shop", "issuer", "invoice", "xdr", "expires"]:
            self.assert_error(400, "prepare", **self.PLAN, **{field: "50.00"})
        for cap in [None, 0.15, "0.99"]:
            self.assert_error(400, "prepare", cap=cap)
        self.assertEqual(self.engine.drafts, 0)
        self.assert_error(400, "reconcile", hash=None)
        payment = self.signed()
        for signature in ("ab", "z" * 128, None, []):
            self.assert_error(400, "submit", hash=payment["hash"], signature=signature)
        self.assertEqual(self.engine.sends, 0)

    def test_reverse_proxy_accepts_only_explicit_https_origin(self):
        self.assertIsNone(public_origin(None))
        good = "https://demo.example:8443"
        self.assertEqual(public_origin(good), good)
        for origin in ("*", "", "https://*.example", "https://invalid", "https://a.b/",
                       "https://example.org/path", "https://a.example@b.example",
                       "https://a.example:65536", "http://demo.example", "https://-x.example"):
            with self.subTest(origin=origin), self.assertRaises(ValueError):
                public_origin(origin)
