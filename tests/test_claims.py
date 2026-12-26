"""Offline claim policy and sender workflow. No keys signed, no network calls."""

import unittest
from unittest.mock import Mock, patch

from stellar_sdk import Claimant, ClaimPredicate, StrKey

from claims import validate_claim
from external_payout import NETWORK, create_payout


BUYER, ISSUER, PAYER = (StrKey.encode_ed25519_public_key(bytes([b]) * 32) for b in (1, 2, 3))
CLAIM = "00000000" + "ae" * 32
DEADLINE = 1700000000
STAMP = "2023-11-14T22:13:20Z"


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.p = dict(buyer=BUYER, issuer=ISSUER, total="1.04")
        self.buyer = dict(destination=BUYER, predicate={"unconditional": True})
        self.recovery = dict(destination=PAYER, predicate={
            "not": {"absBeforeEpoch": str(DEADLINE), "absBefore": STAMP}})
        self.row = dict(id=CLAIM, sponsor=PAYER, asset="DEMO:" + ISSUER, amount="1.0400000",
                        claimants=[self.buyer, self.recovery])

    def test_single_and_dual_payouts_and_both_timestamp_encodings(self):
        single = dict(self.row, claimants=[self.buyer])
        self.assertEqual(validate_claim(single, self.p, CLAIM), {})
        for before in [{"absBefore": STAMP}, {"absBeforeEpoch": str(DEADLINE)},
                       {"abs_before": STAMP, "abs_before_epoch": str(DEADLINE)},
                       self.recovery["predicate"]["not"]]:
            other = dict(self.recovery, predicate={"not": before})
            for pair in ([other, self.buyer], [self.buyer, other]):
                actual = validate_claim(dict(self.row, claimants=pair), self.p, CLAIM, DEADLINE - 1)
                self.assertEqual(actual, dict(reclaimer=PAYER, reclaimAt=DEADLINE))

    def test_sender_becomes_eligible_at_boundary(self):
        for now in (DEADLINE, DEADLINE + 1):
            with self.assertRaisesRegex(ValueError, "sender can take"):
                validate_claim(self.row, self.p, CLAIM, now)
        with self.assertRaisesRegex(ValueError, "no longer available"):
            validate_claim(None, self.p, CLAIM, DEADLINE)

    def test_only_accept_exact_payout_and_recovery_account(self):
        for change in (dict(id="bad"), dict(amount="1.041"), dict(amount="NaN"), dict(amount=1.04),
                       dict(asset="DEMO:" + PAYER), dict(sponsor=ISSUER), dict(sponsor=None),
                       dict(claimants=[self.buyer, self.buyer]), dict(claimants=[self.recovery]),
                       dict(claimants=[self.buyer, self.recovery, self.recovery]),
                       dict(claimants=[dict(self.buyer, predicate={"unconditional": 1})]),
                       dict(claimants=[dict(self.buyer, predicate={"absBefore": STAMP})])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_claim(dict(self.row, **change), self.p, CLAIM, DEADLINE - 1)
        stale = dict(self.p, reclaimer=PAYER, reclaimAt=DEADLINE + 1)
        with self.assertRaisesRegex(ValueError, "terms changed"):
            validate_claim(self.row, stale, CLAIM, DEADLINE - 1)

    def test_reject_unrecognized_and_contradictory_predicates(self):
        for predicate in (None, {}, {"unconditional": True}, {"absBefore": STAMP},
                          {"not": {"relBefore": "300"}}, {"not": {"absBeforeEpoch": 1700000000}},
                          {"not": {"absBefore": STAMP, "absBeforeEpoch": "1700000001"}},
                          {"not": {"abs_before": STAMP, "abs_before_epoch": "1700000001"}},
                          {"not": {"abs_before": STAMP, "absBeforeEpoch": str(DEADLINE)}},
                          {"not": {"absBeforeEpoch": "1.7e9"}}, {"not": {"absBefore": "invalid"}},
                          {"not": {"absBefore": STAMP, "or": []}}, {"not": {"absBefore": STAMP}, "and": []}):
            self.recovery["predicate"] = predicate
            with self.subTest(predicate=predicate), self.assertRaises(ValueError):
                validate_claim(self.row, self.p, CLAIM, DEADLINE - 1)


class SenderTests(unittest.TestCase):
    def setUp(self):
        self.net = Mock()
        self.net.fund.return_value = {"sequence": "45"}
        self.net.get.side_effect = self.read
        self.available = True
        self.built = []

    def read(self, path, **kwargs):
        if path == "/":
            return {"network_passphrase": NETWORK}
        if path == "/ledgers":
            return {"_embedded": {"records": [{"closed_at": STAMP}]}}
        if path.startswith("/accounts/"):
            return {"sequence": "46"}
        if path == "/claimable_balances/" + CLAIM:
            return {"id": CLAIM} if self.available else None
        self.fail(path)

    def build(self, net, builder, payer):
        self.built.append(builder.build().transaction)
        return {"hash": f"{len(self.built):064x}", "ledger": 42}

    def run_sender(self, **kwargs):
        with patch("external_payout._submit", side_effect=self.build), \
                patch("external_payout.creation_id", return_value=CLAIM), \
                patch("external_payout.time.sleep"), \
                patch("external_payout.time.time", return_value=DEADLINE - 45):
            return create_payout(BUYER, ISSUER, "1.04", self.net, **kwargs)

    def test_sender_recovery_builds_time_bounded_claim_on_same_account(self):
        created = []
        final = self.run_sender(return_after=45, reclaim=True, on_created=created.append)
        first, second = self.built
        self.assertEqual(first.source, second.source)
        self.assertEqual(first.source.account_id, final["reclaimer"])
        self.assertEqual(first.preconditions.time_bounds.max_time, DEADLINE - 1)
        pred = ClaimPredicate.predicate_not(ClaimPredicate.predicate_before_absolute_time(DEADLINE))
        self.assertEqual(first.operations[-1].claimants, [Claimant(BUYER), Claimant(final["payer"], pred)])
        self.assertEqual(second.preconditions.time_bounds.min_time, DEADLINE)
        self.assertEqual(second.operations[0].balance_id, CLAIM)
        self.assertEqual(created[0]["reclaimAt"], DEADLINE)
        self.assertNotIn("reclaimHash", created[0])
        self.assertEqual(final["recovery"], "reclaimed")
        self.assertEqual(final["reclaimHash"], f"{2:064x}")

    def test_already_consumed_payout_will_not_be_reclaimed(self):
        self.available = False
        final = self.run_sender(return_after=45, reclaim=True)
        self.assertEqual(len(self.built), 1)
        self.assertEqual(final["recovery"], "payout-unavailable")
        self.assertNotIn("reclaimHash", final)

    def test_delay_validation_happens_before_setup(self):
        for options in (dict(reclaim=True), dict(return_after=0), dict(return_after=True)):
            with self.assertRaises(ValueError):
                self.run_sender(**options)
        self.net.get.assert_not_called()


if __name__ == "__main__":
    unittest.main()
