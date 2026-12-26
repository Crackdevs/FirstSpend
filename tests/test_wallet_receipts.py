"""The shareable receipt must agree with its Stellar transaction and invoice."""
import json
import unittest

from exercise import ARCHIVE, verify_terms


class WalletReceiptTest(unittest.TestCase):
    def test_recorded_terms(self):
        for payment in json.loads(ARCHIVE.read_text(encoding="utf8"))["payments"]:
            verify_terms(payment)

    def test_altered_display_fields(self):
        for field, value in (("orderId", "0" * 32), ("invoice", "1.04"), ("cap", "0.15"),
                             ("xlm", "0.5000000"), ("quotedCost", "0.0000000")):
            payment = json.loads(ARCHIVE.read_text(encoding="utf8"))["payments"][0]
            payment["receipt"][field] = value
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "Receipt terms"):
                verify_terms(payment)

    def test_wrong_operation_list(self):
        payment = json.loads(ARCHIVE.read_text(encoding="utf8"))["payments"][1]
        payment["prepared"]["operations"].reverse()
        with self.assertRaisesRegex(ValueError, "operation list"):
            verify_terms(payment)
