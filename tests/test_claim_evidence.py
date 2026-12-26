"""Synthetic ledger fixtures for external payout creation and sender recovery."""

import unittest
from unittest.mock import Mock

from stellar_sdk import Account, Asset, Claimant, ClaimPredicate, StrKey, TransactionBuilder, xdr

from claim_evidence import verify_source
from engine import NETWORK


BUYER, ISSUER, PAYER, OTHER = (StrKey.encode_ed25519_public_key(bytes([b]) * 32) for b in (1, 2, 3, 4))
CLAIM = "00000000" + "ad" * 32
DEADLINE = 1700000000


class SenderEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.rows = {}
        self.net = Mock()
        self.net.lookup.side_effect = self.rows.__getitem__
        self.receipt = dict(network="stellar:testnet", buyer=BUYER, issuer=ISSUER, payer=PAYER, total="1.04",
                            claim=CLAIM, reclaimer=PAYER, reclaimAt=DEADLINE)
        self.receipt["hash"] = self.creation()
        self.receipt.update(reclaimHash=self.recovery(), reclaimLedger=43, recovery="reclaimed")

    def record(self, tx, operation, ledger, when):
        result = xdr.TransactionResult.from_json_dict(dict(fee_charged="100", ext="v0",
            result={"txsuccess": [{"opinner": operation}]}))
        self.rows[tx.hash_hex()] = dict(hash=tx.hash_hex(), successful=True, ledger=ledger, created_at=when,
                                        envelope_xdr=tx.to_xdr(), result_xdr=result.to_xdr())
        return tx.hash_hex()

    def creation(self, source=None, dual=True):
        entries = [Claimant(BUYER)]
        if dual:
            entries.append(Claimant(PAYER, ClaimPredicate.predicate_not(
                ClaimPredicate.predicate_before_absolute_time(DEADLINE))))
        tx = (TransactionBuilder(Account(PAYER, 42), NETWORK, 100)
              .add_time_bounds(0, DEADLINE - 1)
              .append_create_claimable_balance_op(Asset("DEMO", ISSUER), "1.04", entries, source=source)
              .build())
        result = {"success": StrKey.encode_claimable_balance(bytes.fromhex(CLAIM)[3:])}
        return self.record(tx, {"create_claimable_balance": result}, 42, "2023-11-14T22:12:05Z")

    def recovery(self, sender=PAYER, source=None, balance=CLAIM, extra=False):
        builder = (TransactionBuilder(Account(sender, 43), NETWORK, 100)
                   .add_time_bounds(DEADLINE, DEADLINE + 300)
                   .append_claim_claimable_balance_op(balance, source=source))
        if extra:
            builder.append_payment_op(BUYER, Asset.native(), "1")
        return self.record(builder.build(), {"claim_claimable_balance": "success"},
                           43, "2023-11-14T22:13:20Z")

    def test_verify_single_and_dual_and_actual_reclamation(self):
        self.assertTrue(verify_source(self.net, self.receipt))
        for key in ("reclaimHash", "reclaimLedger", "recovery"):
            self.receipt.pop(key)
        self.assertTrue(verify_source(self.net, self.receipt))
        self.receipt.pop("reclaimAt")
        self.receipt.pop("reclaimer")
        self.receipt["hash"] = self.creation(dual=False)
        self.assertTrue(verify_source(self.net, self.receipt))
        self.net.post.assert_not_called()

    def test_changed_payout_identity_and_predicates(self):
        for change in (dict(issuer=OTHER), dict(total="1.05"), dict(buyer=OTHER), dict(payer=OTHER),
                       dict(reclaimAt=DEADLINE - 1), dict(reclaimer=OTHER), dict(claim="bad"),
                       dict(hash=self.creation(OTHER)), dict(hash=self.creation(dual=False)),
                       dict(network="stellar:mainnet"), dict(hash="zz" * 32)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                verify_source(self.net, dict(self.receipt, **change))

    def test_reject_wrong_sender_claim_ledger_or_extra_payment(self):
        for change in (dict(reclaimHash=self.recovery(sender=OTHER)), dict(reclaimHash=self.recovery(source=OTHER)),
                       dict(reclaimHash=self.recovery(balance="00000000" + "be" * 32)),
                       dict(reclaimHash=self.recovery(extra=True)), dict(reclaimLedger=44)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                verify_source(self.net, dict(self.receipt, **change))
        self.receipt.pop("reclaimHash")
        with self.assertRaises(ValueError):
            verify_source(self.net, self.receipt)

    def test_reject_early_recovery_failed_tx_and_substituted_envelope(self):
        row = self.rows[self.receipt["reclaimHash"]]
        for change in (dict(created_at="2023-11-14T22:13:19Z"), dict(successful=False),
                       dict(envelope_xdr=self.rows[self.receipt["hash"]]["envelope_xdr"])):
            self.rows[self.receipt["reclaimHash"]] = dict(row, **change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                verify_source(self.net, self.receipt)


if __name__ == "__main__":
    unittest.main()
