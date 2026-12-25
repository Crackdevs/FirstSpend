"""Exercise public evidence capture strictly against temporary, synthetic fixtures."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from stellar_sdk import Account, Asset, Claimant, Keypair, StrKey, TransactionBuilder, xdr

import engine
from evidence import capture, validate, verify
from orders import Orders

MERCHANT = "c" * 64
SECRET = "do not archive"
SESSION = "9" * 64


def account():
    return Keypair.random().public_key


class Evidence(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name, "journal.sqlite3")
        self.book = Orders(self.path)
        self.addCleanup(self.book.close)
        self.env = dict(issuer=account(), shop=account())
        self.ledger = {}
        self.net = Mock(spec=engine.Horizon)
        self.net.lookup.side_effect = self.ledger.__getitem__
        self.paid = self.book.issue(MERCHANT, "35.00", self.env)
        self.other = self.book.issue(MERCHANT, "35.00", self.env)
        self.buyer, self.origin = self.payout("50.00", "cd")
        self.write(self.paid, self.buyer, "0.10", 101, False)
        self.write(self.paid, self.buyer, "0.15", 102, True)

    def payout(self, total, tag, external=False):
        claim = "00000000" + tag * 32
        user = account()
        tx = (TransactionBuilder(Account(account(), 42), engine.NETWORK, 100)
              .add_time_bounds(0, 500)
              .append_create_claimable_balance_op(Asset("DEMO", self.env["issuer"]),
                                                  total, [Claimant(user)]).build())
        origin = tx.hash_hex()
        created = {"success": StrKey.encode_claimable_balance(bytes.fromhex(claim)[3:])}
        result = xdr.TransactionResult.from_json_dict(dict(
            fee_charged="100", ext="v0",
            result={"txsuccess": [{"opinner": {"create_claimable_balance": created}}]}))
        self.ledger[origin] = dict(hash=origin, successful=True, result_xdr=result.to_xdr(),
                                   envelope_xdr=tx.to_xdr())
        return (dict(self.env, total=total, buyer=user, sponsor=account(), network="stellar:testnet",
                     funded=False, external=external, claim=claim, extra=SECRET,
                     origin="af" * 32 if external else origin), origin)

    def write(self, order, public, cap, height, paid):
        expires = int(time.time()) + 240
        tx = engine._payment(order, public, cap, height, expires)
        h = tx.hash_hex()
        prepared = dict(hash=h, expires=expires, xdr=tx.to_xdr(), private=SECRET)
        context = dict(info=public, prepared=prepared, cap=cap, token=SECRET)
        self.book.reserve(order, SESSION, context)
        native = {"asset": "native", "amount": "6000000", "destination": public["buyer"]}
        fills = {"seller_id": account(), "offer_id": "1", "asset_sold": "native",
                 "amount_sold": "6000000", "amount_bought": "1200000",
                 "asset_bought": {"credit_alphanum4": {"asset_code": "DEMO", "issuer": public["issuer"]}}}
        conversion = {"success": {"offers": [{"order_book": fills}], "last": native}}
        ops = [{"begin_sponsoring_future_reserves": "success"}, {"change_trust": "success"},
               {"end_sponsoring_future_reserves": "success"}, {"claim_claimable_balance": "success"},
               {"payment": "success"}, {"path_payment_strict_receive": conversion if paid else "over_sendmax"},
               {"revoke_sponsorship": "success" if paid else "low_reserve"}]
        body = {"txsuccess" if paid else "txfailed": [{"opinner": op} for op in ops]}
        result = xdr.TransactionResult.from_json_dict(dict(fee_charged="700", ext="v0", result=body))
        self.ledger[h] = dict(hash=h, envelope_xdr=tx.to_xdr(), result_xdr=result.to_xdr(),
                              successful=paid, ledger=height, fee_charged="700")
        receipt = engine.inspect_payment(order, public, prepared, cap, net=self.net)
        self.book.finalize(dict(receipt, orderId=order["id"], token=SECRET))

    def test_read_only_capture_and_replay(self):
        before = self.path.read_bytes()
        snapshot = capture(self.path)
        self.assertEqual(before, self.path.read_bytes())
        data = json.dumps(snapshot)
        for item in (MERCHANT, SESSION, SECRET, "signature", "session", "owner"):
            self.assertNotIn(item, data)
        self.assertEqual(snapshot["untouched"]["order"]["id"], self.other["id"])
        self.assertNotIn("small", snapshot)
        self.net.reset_mock()
        result = verify(json.loads(data), self.net)
        self.assertEqual(self.net.lookup.call_count, 3)
        self.assertIn("local journal", result[-1])
        self.net.post.assert_not_called()

    def test_external_small_payment_creation_and_latest_unrelated_invoice(self):
        self.book.issue(MERCHANT, "35.00", dict(self.env, issuer=account()))
        other = self.book.issue(MERCHANT, "0.80", self.env)
        info, created = self.payout("1.04", "a2", external=True)
        self.write(other, info, "0.15", 104, True)
        proof = capture(self.path, created)
        self.assertEqual(proof["untouched"]["order"]["id"], self.other["id"])
        self.assertEqual(proof["small"]["order"]["id"], other["id"])
        self.assertIn("1.04 DEMO", "\n".join(verify(proof, self.net)))
        proof["small"]["claimOrigin"] = self.origin
        with self.assertRaisesRegex(ValueError, "creation"):
            verify(proof, self.net)

    def test_reject_wrong_order_mixed_claim_injected_xdr_and_false_credit(self):
        snapshot = capture(self.path)
        for parent, bad in [
            (["paid", "order"], {"id": "00" * 16}),
            (["untouched", "order"], {"id": self.paid["id"]}),
            (["paid", "attempts", 1, "info"], {"claim": "00000000" + "bb" * 32}),
            (["paid", "attempts", 0, "prepared"], {"xdr": self.ledger[self.origin]["envelope_xdr"]}),
            (["paid", "attempts", 1, "receipt"], {"shopTokens": "0.0000000"}),
        ]:
            proof = deepcopy(snapshot)
            target = proof
            for key in parent:
                target = target[key]
            target.update(bad)
            with self.subTest(key=next(iter(bad))), self.assertRaises(ValueError):
                validate(proof)
        snapshot["paid"]["attempts"][1]["receipt"]["fee"] = "800"
        with self.assertRaisesRegex(ValueError, "differs"):
            verify(snapshot, self.net)

    def test_expired_or_pending_invoice_is_not_untouched(self):
        with patch("evidence.time.time", return_value=time.time() + 3601):
            with self.assertRaisesRegex(ValueError, "another open"):
                capture(self.path)
        self.book.reserve(self.other, SESSION, dict(prepared={
            "hash": "ab" * 32, "expires": int(time.time()) + 200}))
        with self.assertRaisesRegex(ValueError, "another open"):
            capture(self.path)
