import unittest
from decimal import Decimal

from reserves import snapshot, target


class ReserveTests(unittest.TestCase):
    def setUp(self):
        self.account = dict(subentry_count=5, num_sponsored=2, num_sponsoring=1,
                            balances=[dict(asset_type="native", balance="3.35", selling_liabilities="0.20")])

    def test_existing_liabilities_and_sponsorship_determine_shortfall(self):
        info = snapshot(self.account, "issuer", 5000000)
        self.assertEqual(info["minimumXlm"], "3.0000000")
        self.assertEqual(info["availableXlm"], "0.1500000")
        self.assertEqual(target(dict(info, existing=True, total="1.04"), {"amount": "0.96"}),
                         Decimal("0.35"))

    def test_trustline_issuer_and_authorization(self):
        line = dict(asset_type="credit_alphanum4", asset_code="DEMO", asset_issuer="other", is_authorized=True)
        self.account["balances"].append(line)
        self.assertFalse(snapshot(self.account, "issuer", 5000000)["funded"])
        line["asset_issuer"] = "issuer"
        self.assertTrue(snapshot(self.account, "issuer", 5000000)["funded"])
        line["is_authorized"] = False
        with self.assertRaises(ValueError):
            snapshot(self.account, "issuer", 5000000)

    def test_reserve_and_liability_limits(self):
        with self.assertRaises(ValueError):
            snapshot(self.account, "issuer", 5000001)
        self.account["balances"][0]["selling_liabilities"] = "0.3500001"
        with self.assertRaises(ValueError):
            snapshot(self.account, "issuer", 5000000)
