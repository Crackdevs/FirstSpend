"""Testnet transaction templates and complete SDK result XDR using offline Horizon fixtures."""

from decimal import Decimal
import time
import unittest
from unittest.mock import Mock, patch

import requests
from stellar_sdk import Keypair, StrKey, TransactionEnvelope, xdr

from engine import Engine, Horizon, Market, NETWORK, Pending, environment, inspect_payment, order_digest
from external_payout import create_payout

CLAIM = "00000000" + "af" * 32


def result_xdr(ops, success=True):
    body = {"txsuccess" if success else "txfailed": [{"opinner": op} for op in ops]}
    return xdr.TransactionResult.from_json_dict({"fee_charged": "700", "result": body, "ext": "v0"}).to_xdr()


def payout_result(digest):
    claim = StrKey.encode_claimable_balance(bytes.fromhex(CLAIM)[3:])
    return {"hash": digest, "successful": True, "result_xdr": result_xdr([{"create_claimable_balance": {"success": claim}}])}


class Transport(unittest.TestCase):
    def test_missing_response_looks_up_the_original_hash(self):
        net = Horizon()
        net.http = Mock()
        net.http.post.side_effect = requests.Timeout()
        self.assertIsNone(net.post(Mock()))
        net.http.get.return_value.json.return_value = {"hash": "af" * 32}
        self.assertEqual(net.lookup("af" * 32)["hash"], "af" * 32)
        net.http.post.assert_called_once()

    def test_first_failure_is_reported(self):
        net = Horizon()
        net.http = Mock()
        response = net.http.post.return_value
        response.status_code = 400
        response.json.return_value = {"extras": {"result_codes": {
            "transaction": "tx_failed",
            "operations": ["op_success"] * 5 + ["op_over_source_max", "op_low_reserve"]}}}
        self.assertEqual(net.post(Mock()), "op_over_source_max")
        response.json.return_value = {"extras": {"result_codes": {"transaction": "tx_too_late"}}}
        with self.assertRaises(ValueError):
            net.post(Mock())


class Checkout(unittest.TestCase):
    def setUp(self):
        market = patch("engine._MARKET", Market())
        self.market = market.start()
        self.addCleanup(market.stop)
        self.start()

    def start(self, funded=False, total="50.00", external=False):
        self.key = Keypair.random()
        self.engine = Engine(self.key.raw_public_key().hex(), funded, total, external)
        self.net = Mock(spec=Horizon)
        self.engine._net = self.net
        self.p = self.engine._pub
        self.issuer = self.p["issuer"]
        self.claim = {"asset": "DEMO:" + self.issuer, "amount": total,
                      "claimants": [{"destination": self.p["buyer"], "predicate": {"unconditional": True}}],
                      "id": CLAIM}
        self.sponsor = {"sequence": "233", "num_sponsoring": 0}
        self.buyer = {"balances": [{"asset_type": "native", "balance": "1.6" if funded else "1"}],
                      "num_sponsored": 0}
        self.shop = {"balances": [self.line("12.99")]}
        self.order = dict(id="aa" * 16, amount="35.00", shop=self.p["shop"], issuer=self.issuer,
                          expires=int(time.time()) + 900)
        self.net.fund.return_value = self.sponsor
        self.net.get.side_effect = self.read
        self.net.lookup.side_effect = payout_result
        self.net.post.return_value = None
        self.state = self.engine.setup()
        self.setup_calls = list(self.net.post.call_args_list)
        self.setup_tx = self.setup_calls[-1].args[0]
        self.net.reset_mock()
        self.net.lookup.side_effect = None
        self.route = {"path": [], "source_asset_code": "DEMO", "source_asset_issuer": self.issuer,
                      "destination_asset_type": "native", "destination_amount": "0.60", "source_amount": "0.12"}

    def line(self, amount):
        return {"asset_type": "credit_alphanum4", "asset_code": "DEMO", "asset_issuer": self.issuer,
                "balance": amount, "is_authorized": True, "limit": "100", "buying_liabilities": "0"}

    def read(self, path, **params):
        if path == "/paths/strict-receive":
            self.assertEqual(params["source_assets"], "DEMO:" + self.issuer)
            return {"_embedded": {"records": [self.route]}}
        return {"/": {"network_passphrase": NETWORK},
                "/claimable_balances/" + CLAIM: self.claim,
                "/accounts/" + self.p["buyer"]: self.buyer if self.p.get("origin") else None,
                "/accounts/" + self.p["shop"]: self.shop,
                "/accounts/" + self.market.source.public_key: self.sponsor,
                "/accounts/" + self.p["sponsor"]: self.sponsor}[path]

    def approve(self, quote):
        return self.key.sign(bytes.fromhex(quote["hash"])).hex()

    def result(self, q, fail=None, spent="1200000"):
        path = {"success": {"offers": [{"order_book": {
            "seller_id": self.p["maker"], "offer_id": "1", "asset_sold": "native",
            "amount_sold": "6000000", "asset_bought": {"credit_alphanum4": {
                "asset_code": "DEMO", "issuer": self.issuer}}, "amount_bought": spent}}],
            "last": {"destination": self.p["buyer"], "asset": "native", "amount": "6000000"}}}
        ops = {"BeginSponsoringFutureReserves": {"begin_sponsoring_future_reserves": "success"},
               "ChangeTrust": {"change_trust": "success"},
               "EndSponsoringFutureReserves": {"end_sponsoring_future_reserves": "success"},
               "ClaimClaimableBalance": {"claim_claimable_balance": "success"},
               "Payment": {"payment": "no_trust" if fail == "shop" else "success"},
               "PathPaymentStrictReceive": {"path_payment_strict_receive": "over_sendmax" if fail == "cap" else path},
               "RevokeSponsorship": {"revoke_sponsorship": "low_reserve" if fail else "success"}}
        result = result_xdr([ops[name] for name in q["operations"]], not fail)
        self.net.lookup.return_value = dict(hash=q["hash"], envelope_xdr=q["xdr"], result_xdr=result,
                                             successful=not fail, ledger=489, fee_charged="700")

    def test_setup_shared_market_is_lazy_and_buyers_isolated(self):
        self.assertEqual(self.p["buyer"], self.key.public_key)
        self.assertFalse(self.engine._buyer.can_sign())
        self.assertEqual(len(self.setup_calls), 2)
        self.assertEqual(len(self.setup_calls[0].args[0].signatures), 4)
        self.assertIsNone(self.market._shop)
        self.assertIsNone(self.market._maker)
        self.assertEqual(self.state["origin"], self.setup_tx.hash_hex())
        self.assertEqual(len(self.setup_tx.signatures), 2)
        self.assertEqual(self.setup_tx.transaction.operations[-1].claimants[0].destination, self.key.public_key)
        self.assertEqual(self.setup_tx.transaction.operations[0].starting_balance, "1")
        self.assertEqual(self.engine.setup(), self.state)
        self.net.post.assert_not_called()
        old = self.state
        self.start()
        self.assertEqual(len(self.setup_calls), 1)
        for role in ("shop", "maker", "issuer"):
            self.assertEqual(old[role], self.state[role])
        for role in ("sponsor", "buyer"):
            self.assertNotEqual(old[role], self.state[role])

    def test_sign_and_verify_partial_on_nonempty_shop(self):
        q = self.engine.prepare(self.order, "0.15")
        tx = TransactionEnvelope.from_xdr(q["xdr"], NETWORK)
        self.assertEqual(q["hash"], tx.hash_hex())
        self.assertEqual([], tx.signatures)
        self.assertEqual(q["expires"], tx.transaction.preconditions.time_bounds.max_time)
        self.assertEqual(tx.transaction.memo.memo_hash, order_digest(self.order))
        self.assertEqual(tx.transaction.fee, 7000)
        self.assertEqual(q["operations"], ["BeginSponsoringFutureReserves", "ChangeTrust",
                         "EndSponsoringFutureReserves", "ClaimClaimableBalance", "Payment",
                         "PathPaymentStrictReceive", "RevokeSponsorship"])
        ops = tx.transaction.operations
        self.assertEqual(ops[3].balance_id, self.claim["id"])
        self.assertEqual(ops[4].destination.account_id, self.p["shop"])
        self.assertEqual(ops[5].destination.account_id, self.p["buyer"])
        self.assertEqual(ops[5].send_max, "0.15")
        self.assertTrue(all(op.source.account_id == self.p["buyer"] for op in ops[1:-1]))
        self.result(q)
        result = self.engine.submit(self.approve(q))
        submitted = self.net.post.call_args.args[0]
        self.assertEqual(submitted.hash_hex(), q["hash"])
        self.assertEqual(len(submitted.signatures), 2)
        for role, signature in zip(("buyer", "sponsor"), submitted.signatures):
            Keypair.from_public_key(self.p[role]).verify(tx.hash(), signature.signature)
        self.assertEqual(result["buyerTokens"], "14.8800000")
        self.assertEqual(result["buyerXlm"], "1.6000000")
        self.assertEqual(result["shopTokens"], "35.0000000")
        self.assertEqual(result["code"], "tx_success")
        self.assertEqual(result["sponsoring"], 0)
        self.assertFalse(result["claimAvailable"])
        self.assertEqual(result, self.engine.reconcile())
        with self.assertRaises(ValueError):
            self.engine.submit(self.approve(q))
        with self.assertRaises(ValueError):
            self.engine.prepare(self.order, "0.15")
        self.net.post.assert_called_once()

    def test_failed_attempt_can_be_checked_after_success(self):
        q = self.engine.prepare(self.order, "0.10")
        self.result(q, "cap")
        old_row = self.net.lookup.return_value
        result = self.engine.submit(self.approve(q))
        self.assertFalse(result["success"])
        self.assertTrue(result["claimAvailable"])
        self.assertEqual(result["code"], "op_over_source_max")
        self.sponsor["sequence"] = "234"
        retry = self.engine.prepare(self.order, "0.15")
        self.result(retry)
        self.assertTrue(self.engine.submit(self.approve(retry))["success"])
        self.claim = None
        self.net.lookup.return_value = old_row
        self.net.get.reset_mock()
        self.assertEqual(result, inspect_payment(self.order, self.state, q, "0.10", net=self.net))
        self.net.get.assert_not_called()

    def test_unfunded_exact_small(self):
        self.start(total="1.04")
        q = self.engine.prepare(dict(self.order, amount="1.04"))
        self.assertEqual(len(q["operations"]), 6)
        self.assertEqual(q["operations"][-1], "ChangeTrust")
        self.result(q)
        result = self.engine.submit(self.approve(q))
        self.assertEqual(result["buyerXlm"], "1.0000000")
        self.assertEqual(result["buyerTokens"], "0.0000000")
        self.assertEqual(result["shopTokens"], "1.0400000")

    def test_prefunded_skips_sponsorship(self):
        for amount, change in [("49.99", True), ("50.00", False)]:
            with self.subTest(amount=amount):
                self.start(True)
                self.assertEqual(self.setup_tx.transaction.operations[0].starting_balance, "1.6")
                with self.assertRaises(ValueError):
                    self.engine.prepare(self.order, "0.15")
                q = self.engine.prepare(dict(self.order, amount=amount))
                names = ["ChangeTrust", "ClaimClaimableBalance", "Payment"]
                self.assertEqual(q["operations"], names if change else names + ["ChangeTrust"])
                self.result(q)
                result = self.engine.submit(self.approve(q))
                self.assertTrue(result["success"])
                self.assertEqual(result["buyerXlm"], "1.6000000")
                self.assertEqual(result["buyerTokens"], "0.0100000" if change else "0.0000000")

    def test_input_policy(self):
        for value in ("", "AA" * 31, None, 1024, "z" * 64):
            with self.subTest(value=value), self.assertRaises(ValueError):
                Engine(value)
        for invoice, cap in [("0.00", "0.15"), ("0.001", "0.15"), ("49.86", "0.15"), ("50.00", "0.15"),
                             ("35.00", None), ("35.00", "0.14"), ("35.00", 0.15), ("-1", "0.15"),
                             ("Inf", None), ("NaN", None), ("2e1", None), (None, None), (51, None)]:
            with self.subTest(invoice=invoice, cap=cap), self.assertRaises(ValueError):
                self.engine.prepare(dict(self.order, amount=invoice), cap)
        self.net.get.assert_not_called()

    def test_small_payout_buys_only_the_missing_reserve_and_never_uses_the_bill(self):
        self.start(total="1.04")
        self.route.update(destination_amount="0.5000000", source_amount="0.1000000")
        for bill, limit in [("0.89", "0.15"), ("0.93", "0.11"), ("0.94", "0.10")]:
            q = self.engine.prepare(dict(self.order, amount=bill), limit)
            swap = TransactionEnvelope.from_xdr(q["xdr"], NETWORK).transaction.operations[5]
            self.assertEqual(Decimal(swap.send_max), Decimal(limit))
            self.assertEqual(q["xlm"], "0.5000000")
        with self.assertRaisesRegex(ValueError, "above the 0.09"):
            self.engine.prepare(dict(self.order, amount="0.95"), "0.09")
        self.net.post.assert_not_called()

    def test_return_deadline_caps_the_signed_time_window(self):
        cutoff = int(time.time()) + 65
        payer = Keypair.random().public_key
        self.claim.update(sponsor=payer)
        self.claim["claimants"].append({"destination": payer, "predicate": {
            "not": {"abs_before_epoch": str(cutoff)}}})
        self.p.update(external=True, reclaimAt=cutoff, reclaimer=payer)
        draft = self.engine.prepare(self.order, "0.15")
        self.assertEqual(draft["expires"], cutoff-1)
        with patch("time.time", return_value=cutoff), self.assertRaisesRegex(ValueError, "expired"):
            self.engine.submit(self.approve(draft))
        self.net.post.assert_not_called()

    def test_claim_and_line_checks(self):
        for field, other in [("amount", "49"), ("id", "a" * 72), ("asset", "DEMO:" + self.p["shop"]),
                             ("claimants", []), ("claimants", [{"destination": self.p["buyer"],
                                                                 "predicate": {"abs_before": "2040"}}])]:
            with self.subTest(field=field), patch.dict(self.claim, {field: other}), self.assertRaises(ValueError):
                self.engine.prepare(self.order, "0.15")
        with patch.dict(self.shop["balances"][0], {"limit": "35", "buying_liabilities": "1"}), self.assertRaises(ValueError):
            self.engine.prepare(self.order, "0.15")
        self.buyer["balances"].append(self.line("1"))
        with self.assertRaises(ValueError):
            self.engine.prepare(self.order, "0.15")
        self.net.post.assert_not_called()

    def test_signature_quote_and_expiry_binding(self):
        self.order["expires"] = int(time.time()) + 40
        old = self.engine.prepare(self.order, "0.10")
        new = self.engine.prepare(self.order, "0.15")
        self.assertEqual(new["expires"], self.order["expires"])
        other = Keypair.random().sign(bytes.fromhex(new["hash"])).hex()
        for bad in (other, self.approve(old), "00", None):
            with self.assertRaises(ValueError):
                self.engine.submit(bad)
        with patch("engine.time.time", return_value=new["expires"]), self.assertRaises(ValueError):
            self.engine.submit(self.approve(new))
        self.net.post.assert_not_called()

    def test_pending_reconciles_original_hash_without_resubmit(self):
        quote = self.engine.prepare(self.order, "0.15")
        self.net.lookup.side_effect = requests.Timeout()
        with self.assertRaises(Pending):
            self.engine.submit(self.approve(quote))
        with self.assertRaises(Pending):
            self.engine.prepare(self.order, "0.15")
        with self.assertRaises(Pending):
            self.engine.submit(self.approve(quote))
        self.net.lookup.side_effect = None
        self.result(quote)
        self.net.lookup.return_value["hash"] = "00" * 32
        with self.assertRaises(Pending):
            self.engine.reconcile()
        self.result(quote)
        result = self.engine.reconcile()
        self.assertTrue(result["success"])
        self.net.lookup.assert_called_with(quote["hash"])
        self.net.post.assert_called_once()

    def test_order_specific_receipt_and_realized_cost(self):
        q = self.engine.prepare(self.order, "0.15")
        self.result(q, spent="1300000")
        self.assertEqual(q["cost"], "0.1200000")
        actual = inspect_payment(self.order, self.state, q, "0.15", net=self.net)
        self.assertEqual(actual["cost"], "0.1300000")
        self.assertEqual(actual["buyerTokens"], "14.8700000")
        for item in (dict(id="bb" * 16), dict(amount="34.99"), dict(shop=self.p["maker"]),
                     dict(issuer=self.p["buyer"]), dict(expires=self.order["expires"] + 1)):
            with self.subTest(item=item), self.assertRaises(Pending):
                inspect_payment(dict(self.order, **item), self.state, q, "0.15", net=self.net)
        self.result(q, spent="1600000")
        with self.assertRaises(Pending):
            inspect_payment(self.order, self.state, q, "0.15", net=self.net)

    def test_merchant_rejection_is_not_a_price_rejection(self):
        q = self.engine.prepare(self.order, "0.15")
        self.result(q, "shop")
        result = self.engine.submit(self.approve(q))
        self.assertEqual(result["code"], "op_no_trust")
        self.assertEqual(result["shopTokens"], "0.0000000")
        self.assertTrue(result["claimAvailable"])

    def test_no_route_and_excessive_quote_fail_closed(self):
        for change in (dict(path=[{"asset_type": "native"}]), dict(source_asset_issuer=self.p["maker"]),
                       dict(source_amount="0.1500001"), dict(destination_amount="1.2")):
            with self.subTest(change=change), patch.dict(self.route, change), self.assertRaises(ValueError):
                self.engine.prepare(self.order, "0.15")
        with patch.dict(self.route, source_amount="0.09"), self.assertRaises(ValueError):
            self.engine.prepare(self.order, "0.10")
        self.net.post.assert_not_called()

    def test_external_claim_and_standalone_payer(self):
        self.start(total="1.04", external=True)
        self.assertIsNone(self.state["claim"])
        self.assertEqual(len(self.setup_tx.transaction.operations), 2)
        with self.assertRaises(ValueError):
            self.engine.prepare(dict(self.order, amount="1.04"))
        with patch.dict(self.claim, amount="2.04"), self.assertRaises(ValueError):
            self.engine.attach(CLAIM)
        self.assertEqual(self.engine.attach(CLAIM)["claim"], CLAIM)
        with self.assertRaises(ValueError):
            self.engine.attach("00000000" + "ab" * 32)
        net = Mock(spec=Horizon)
        net.get.return_value = {"network_passphrase": NETWORK}
        net.fund.return_value = self.sponsor
        net.lookup.side_effect = payout_result
        receipt = create_payout(self.p["buyer"], self.issuer, "1.04", net)
        self.assertEqual(receipt["claim"], CLAIM)
        self.assertNotIn(receipt["payer"], environment().values())
        tx = net.post.call_args.args[0]
        self.assertEqual(len(tx.signatures), 1)
        Keypair.from_public_key(receipt["payer"]).verify(tx.hash(), tx.signatures[0].signature)
        ops = tx.transaction.operations
        self.assertEqual(ops[1].dest_amount, "1.04")
        self.assertEqual(ops[-1].claimants[0].destination, self.p["buyer"])
        self.assertEqual(ops[-1].asset.issuer, self.issuer)


if __name__ == "__main__":
    unittest.main()
