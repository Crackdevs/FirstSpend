"""Cross-check Python SDK transactions in the browser verifier. No requests or npm."""

from pathlib import Path
import json
import shutil
import subprocess
import time
import unittest
from unittest.mock import patch

from stellar_sdk import HashMemo, Keypair, TextMemo, TransactionEnvelope

from engine import Engine, NETWORK


ROOT = Path(__file__).resolve().parents[1]
RUN_CHECKS = """
global.window = global;
global.StellarSdk = require('./web/vendor/stellar-sdk.min.js');
require('./web/verify.js');
const rows = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
(async () => {
  const results = [];
  for (const [quote, state, order, cap, publicHex] of rows) {
    try {
      if (firstSpendAddress(publicHex) !== state.buyer) throw new Error("Raw key mismatch");
      if (await verifyPayment(quote, state, order, cap) !== true) throw new Error("Expected true");
      results.push("approved");
    } catch (e) {
      results.push(e.message);
    }
  }
  console.log(JSON.stringify(results));
})();
"""


def fixture(invoice="35.00", cap="0.15", funded=False, total="50.00"):
    """Use the actual Python payment builder with a synthetic Horizon snapshot."""
    hex_key = Keypair.random().raw_public_key().hex()
    engine = Engine(hex_key, funded, total=total)
    engine._pub.update(network="stellar:testnet", claim="00000000" + "ab" * 32)
    state = engine._pub
    claim = {"asset": "DEMO:" + state["issuer"], "id": state["claim"], "amount": total,
             "claimants": [{"destination": state["buyer"], "predicate": {"unconditional": True}}]}
    shop_line = {"asset_issuer": state["issuer"], "asset_code": "DEMO", "balance": "0",
                 "buying_liabilities": "0", "limit": "100", "is_authorized": True}
    order = {"id": "aa" * 16, "shop": state["shop"], "issuer": state["issuer"],
             "amount": invoice, "expires": int(time.time()) + 900}
    balance = {"asset_type": "native", "balance": "1.6" if funded else "1"}
    accounts = [{"balances": [balance]}, {"balances": [shop_line]}, {"sequence": "88888888888888888"}]
    with (patch.object(engine, "_claim", return_value=claim),
          patch.object(engine, "_accounts", return_value=accounts),
          patch.object(engine, "_route", return_value="0.1200000")):
        quote = engine.prepare(order, cap)
    return quote, state, order, cap, hex_key


@unittest.skipUnless(shutil.which("node"), "Install node to check the browser verifier")
class BrowserVerifierTests(unittest.TestCase):
    def verify(self, cases, should_pass):
        output = subprocess.run(["node", "-e", RUN_CHECKS], cwd=ROOT,
                                input=json.dumps(list(cases.values())), capture_output=True,
                                text=True, timeout=45)
        self.assertEqual(output.returncode, 0, output.stderr[-600:])
        results = json.loads(output.stdout)
        self.assertEqual(len(cases), len(results))
        for name, result in zip(cases, results):
            with self.subTest(case=name):
                self.assertEqual(result == "approved", should_pass, result)

    def test_python_envelopes_authorized_by_javascript(self):
        self.verify({"partial": fixture(), "forced rollback": fixture("35.00", "0.10"),
                     "exact": fixture("50.00", None), "partial funded": fixture("49.99", None, True),
                     "exact funded": fixture("50.00", None, True), "one cent": fixture("0.01"),
                     "small payout": fixture("0.75", total="1.04"),
                     "small exact": fixture("1.04", None, total="1.04")}, True)

    def test_differences_rejected_before_signing(self):
        q, s, order, cap, raw = args = fixture()
        cases = {
            "invoice": (q, s, dict(order, amount="34.99"), cap, raw),
            "invoice amount type": (q, s, dict(order, amount=35), cap, raw),
            "same price, different order": (q, s, dict(order, id="ab" * 16), cap, raw),
            "replaced issuer": (q, s, dict(order, issuer=Keypair.random().public_key), cap, raw),
            "replaced destination": (q, s, dict(order, shop=Keypair.random().public_key), cap, raw),
            "lengthened expiry": (q, s, dict(order, expires=order['expires'] + 1), cap, raw),
            "expired order": (q, s, dict(order, expires=int(time.time()) - 1), cap, raw),
            "cap": (q, s, order, "0.10", raw),
            "payout too small": (q, dict(s, total="35.11"), order, cap, raw),
            "wrong reserve": (dict(q, xlm="0.5000000"), *args[1:]),
            "quote too high": (dict(q, cost="0.1500001"), *args[1:]),
            "free quote": (dict(q, cost="0"), *args[1:]),
            "precision": (dict(q, cost="0.12000000"), *args[1:]),
            "malformed quote": (dict(q, cost="0.12abc"), *args[1:]),
            "alternate buyer key": (*args[:-1], "ee" * 32),
            "invalid key": (*args[:-1], "g" * 64),
            "wrong branch": (q, dict(s, funded=True), order, None, raw),
            "invalid reserve mode": (q, dict(s, funded="false"), order, cap, raw),
            "non-Testnet session": (q, dict(s, network="stellar:pubnet"), order, cap, raw),
            "claim": (q, dict(s, claim="00000000" + "de" * 32), order, cap, raw),
            "digest": (dict(q, hash="0" * 64), *args[1:]),
            "late": (dict(q, expires=int(time.time()) - 1), *args[1:]),
            "time mismatch": (dict(q, expires=q["expires"] - 10), *args[1:]),
            "wrong network": (dict(q, hash=TransactionEnvelope.from_xdr(
                q["xdr"], "Public Global Stellar Network ; September 2015").hash_hex()), *args[1:]),
        }
        test_plan = fixture("35.00", "0.10")
        cases["test might settle"] = (dict(test_plan[0], cost="0.0999999"), *test_plan[1:])
        funded_plan = fixture("35.00", None, True)
        cases["conversion on funded order"] = (dict(funded_plan[0], cost="0.12"), *funded_plan[1:])
        for field in ("shop", "issuer", "sponsor"):
            cases[field] = (q, dict(s, **{field: Keypair.random().public_key}), order, cap, raw)
        # Each modified envelope gets its own matching hash. Merely hashing the
        # offered envelope cannot reject these cases.
        for case in ("high fee", "extra operation", "memo", "foreign digest", "signed", "extra source",
                     "large conversion"):
            tx = TransactionEnvelope.from_xdr(q["xdr"], NETWORK)
            ops = tx.transaction.operations
            if case == "high fee":
                tx.transaction.fee += 1
            elif case == "extra operation":
                ops.append(ops[4])
            elif case == "memo":
                tx.transaction.memo = TextMemo("altered")
            elif case == "foreign digest":
                tx.transaction.memo = HashMemo(bytes.fromhex("ba" * 32))
            elif case == "signed":
                tx.sign(Keypair.random())
            elif case == "extra source":
                ops[4].source = None
            else:
                ops[5].dest_amount = "0.7"
            cases[case] = (dict(q, xdr=tx.to_xdr(), hash=tx.hash_hex()), *args[1:])
        self.verify(cases, False)

    def test_extension_bridge_offline(self):
        output = subprocess.run(["node", "tests/check_connected.cjs"], cwd=ROOT, capture_output=True,
                                text=True, timeout=45)
        self.assertEqual(output.returncode, 0, output.stderr[-600:])

    def test_disposable_wallet_offline(self):
        output = subprocess.run(["node", "tests/check_wallet.cjs"], cwd=ROOT, capture_output=True,
                                text=True, timeout=15)
        self.assertEqual(output.returncode, 0, output.stderr[-600:])
        self.assertEqual(output.stdout.strip(), "passed")
