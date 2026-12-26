"""Offline source-sequence proof fixtures. No signer, network or payment."""
from datetime import datetime, timezone
import unittest
from unittest.mock import Mock, patch

import requests
from stellar_sdk import StrKey

from engine import HORIZON, NETWORK, _payment
from recovery import unapplied_ledger


def response(data, headers=None):
    result = Mock(status_code=200, headers=headers or {})
    result.json.return_value = data
    return result


class ExpiryProofTests(unittest.TestCase):
    def setUp(self):
        issuer, shop, sponsor, buyer = [StrKey.encode_ed25519_public_key(bytes([k]) * 32) for k in range(4)]
        self.expiry = 1_800_000_000
        self.order = dict(id="a" * 32, issuer=issuer, shop=shop, amount="35.00", expires=self.expiry+300)
        info = dict(issuer=issuer, shop=shop, sponsor=sponsor, buyer=buyer, funded=True,
                    total="50.00", claim="00000000" + "f" * 64, network="stellar:testnet")
        tx = _payment(self.order, info, None, 200, self.expiry)
        draft = dict(hash=tx.hash_hex(), xdr=tx.to_xdr(), expires=self.expiry)
        self.context = dict(info=info, prepared=draft, cap=None)
        self.account = dict(account_id=sponsor, sequence="200", last_modified_ledger=111)
        self.head = {"Latest-Ledger": "999"}
        self.ledger = dict(sequence=999, closed_at=self.stamp(1))
        self.http = self.enterContext(patch("recovery.requests.Session")).return_value.__enter__.return_value

    def stamp(self, seconds):
        return datetime.fromtimestamp(self.expiry + seconds, timezone.utc).isoformat().replace("+00:00", "Z")

    def prove(self):
        self.http.get.side_effect = [response(self.account, self.head), response(self.ledger)]
        return unapplied_ledger(self.order, self.context)

    def test_unconsumed_source_sequence_at_later_ledger(self):
        self.assertEqual(self.prove(), 999)
        self.assertEqual([c.args[0] for c in self.http.get.call_args_list],
                         [HORIZON + "/accounts/" + self.account["account_id"], HORIZON + "/ledgers/999"])
        self.http.post.assert_not_called()

    def test_ledger_clock_and_header_must_agree(self):
        for seconds in (-1, 0):
            self.ledger.update(closed_at=self.stamp(seconds))
            self.assertIsNone(self.prove())
        self.ledger.update(closed_at=self.stamp(10), sequence=998)
        self.assertIsNone(self.prove())
        self.head.clear()
        self.assertIsNone(self.prove())

    def test_missing_changed_or_wrong_sponsor_keeps_lock(self):
        for seq in ("199", "201", "400"):
            self.account["sequence"] = seq
            self.assertIsNone(self.prove())
        self.account.update(sequence="200", account_id=self.order["issuer"])
        self.assertIsNone(self.prove())
        self.http.get.side_effect = requests.Timeout()
        self.assertIsNone(unapplied_ledger(self.order, self.context))
        self.http.get.side_effect = [Mock(status_code=404)]
        self.assertIsNone(unapplied_ledger(self.order, self.context))

    def test_rebuild_before_lookup_rejects_wrong_terms_and_time(self):
        self.order["id"] = "b" * 32
        self.assertIsNone(self.prove())
        self.order["id"] = "a" * 32
        self.context["prepared"]["expires"] -= 100
        self.assertIsNone(self.prove())
        self.http.get.assert_not_called()
