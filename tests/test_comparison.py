"""Offline wire-format comparison. No live transactions or participant observations."""

from decimal import Decimal as D
from secrets import token_hex
import unittest

from stellar_sdk import Account, Asset, Keypair, TransactionBuilder, TransactionEnvelope

from engine import BASE_FEE, NETWORK, _payment, order_digest
from reserves import ceiling, snapshot


EXPIRES = 1700000000  # Deliberately expired. These are offline fixtures only.


class CheckoutComparison(unittest.TestCase):
    def wire(self, envelope, *keys):
        """Round-trip the signed envelope and verify every signature against its public key."""
        for key in keys:
            envelope.sign(key)
        actual = TransactionEnvelope.from_xdr(envelope.to_xdr(), NETWORK)
        self.assertEqual(actual.hash_hex(), envelope.hash_hex())
        self.assertEqual(len(actual.signatures), len(keys))
        for signature, key in zip(actual.signatures, keys, strict=True):
            public = Keypair.from_public_key(key.public_key)
            self.assertEqual(signature.signature_hint, public.signature_hint())
            public.verify(actual.hash(), signature.signature)
        return actual

    def compare(self, opening, total, bill):
        buyer, sponsor = Keypair.random(), Keypair.random()
        user = buyer.public_key
        shop, issuer = Keypair.random().public_key, Keypair.random().public_key
        asset = Asset("DEMO", issuer)
        claim = "00000000" + token_hex(32)
        order = dict(id=token_hex(16), amount=bill, issuer=issuer, shop=shop, expires=EXPIRES)
        account = dict(subentry_count=0, num_sponsored=0, num_sponsoring=0,
                       balances=[dict(asset_type="native", balance=opening, selling_liabilities="0")])
        profile = snapshot(account, issuer, 5_000_000)
        funded = opening == "1.60"
        self.assertEqual(profile["funded"], funded)
        self.assertEqual(D(profile["availableXlm"]), D(opening) - 1)
        self.assertFalse(profile["hasLine"])

        def ordinary(sequence):
            return TransactionBuilder(Account(user, sequence), NETWORK, BASE_FEE).add_time_bounds(0, EXPIRES)

        def receive(builder):
            return builder.append_change_trust_op(asset).append_claim_claimable_balance_op(claim)

        def pay(builder):
            return builder.append_payment_op(shop, asset, bill)

        def check_ops(ops):
            self.assertEqual([type(op).__name__ for op in ops],
                             ["ChangeTrust", "ClaimClaimableBalance", "Payment"])
            trust, collect, payment = ops
            self.assertEqual((trust.asset, collect.balance_id), (asset, claim))
            self.assertEqual((payment.destination.account_id, payment.asset, D(payment.amount)),
                             (shop, asset, D(bill)))

        # The ordinary wallet already batches setup and collection. Its later payment
        # requires a separate signed envelope. These are plans even if reserve is short.
        split = [self.wire(receive(ordinary(40)).build(), buyer), self.wire(pay(ordinary(41)).build(), buyer)]
        self.assertEqual([e.transaction.sequence for e in split], [41, 42])
        self.assertEqual([len(e.transaction.operations) for e in split], [2, 1])
        self.assertEqual(sum(len(e.signatures) for e in split), 2)
        self.assertTrue(all(e.transaction.source.account_id == user for e in split))
        check_ops([op for e in split for op in e.transaction.operations])
        bid = D(sum(e.transaction.fee for e in split)) / 10_000_000
        self.assertEqual(bid, D("0.0003"))
        self.assertEqual(D(opening) >= D("1.50") + bid, funded)

        # Control for batching alone. Stellar can combine all three operations
        # in one buyer-signed transaction without a sponsor.
        combined = self.wire(pay(receive(ordinary(40))).build(), buyer)
        check_ops(combined.transaction.operations)
        self.assertEqual(combined.transaction.fee, sum(e.transaction.fee for e in split))

        for existing in (True, False):
            info = dict(profile, existing=existing, buyer=user, sponsor=sponsor.public_key, issuer=issuer,
                        shop=shop, total=total, claim=claim, network="stellar:testnet")
            cap = None if funded else ceiling(D(total) - D(bill))
            checkout = self.wire(_payment(order, info, cap, 65, EXPIRES), buyer, sponsor)
            tx = checkout.transaction
            self.assertEqual(tx.source.account_id, sponsor.public_key)
            self.assertEqual(tx.memo.memo_hash, order_digest(order))
            self.assertEqual(tx.fee, (3 if funded else 7) * BASE_FEE)
            ops = tx.operations
            if funded:
                self.assertIsNone(cap)
                core = ops
            else:
                self.assertEqual([type(op).__name__ for op in ops],
                                 ["BeginSponsoringFutureReserves", "ChangeTrust", "EndSponsoringFutureReserves",
                                  "ClaimClaimableBalance", "Payment", "PathPaymentStrictReceive", "RevokeSponsorship"])
                self.assertEqual(ops[0].sponsored_id, user)
                self.assertEqual((ops[-1].trustline.account_id, ops[-1].trustline.asset), (user, asset))
                swap = ops[-2]
                self.assertEqual((swap.send_asset, swap.dest_asset, swap.destination.account_id),
                                 (asset, Asset.native(), user))
                self.assertEqual(D(swap.dest_amount), D("0.50" if existing else "0.60"))
                self.assertEqual(D(swap.send_max), D("0.15"))
                self.assertLessEqual(D(swap.send_max), D(total) - D(bill))
                self.assertTrue(all(op.source.account_id == user for op in ops[1:-1]))
                core = [ops[1], ops[3], ops[4]]
            self.assertTrue(all(op.source.account_id == user for op in core))
            check_ops(core)

    def test_matched_funded_and_low_reserve_routes(self):
        for opening in ("1.60", "1.00"):
            for total, bill in (("1.04", "0.80"), ("50.00", "35.00")):
                with self.subTest(opening=opening, total=total, bill=bill):
                    self.compare(opening, total, bill)


if __name__ == "__main__":
    unittest.main()
