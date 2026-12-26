"""Team-run integration exercise. No private keys or real participant data are recorded.

Without flags, re-read the published transactions. --run PATH explicitly creates
disposable Testnet accounts, claims, payments and sender recovery. No mainnet mode.
"""
import argparse
from decimal import Decimal
import json
from pathlib import Path
import secrets
import subprocess
import time

from stellar_sdk import Keypair, TransactionEnvelope

from engine import Horizon, NETWORK, _builder, send_setup, inspect_payment
from external_payout import create_payout
from reserves import target
from server import Service

ROOT = Path(__file__).resolve().parent
ARCHIVE = ROOT / "docs" / "wallet-proof.json"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def browser_check(quote, info, order, cap):
    js = """
    global.window = global;
    global.StellarSdk = require('./web/vendor/stellar-sdk.min.js');
    require('./web/verify.js');
    verifyPayment(...JSON.parse(require('node:fs').readFileSync(0,'utf8')))
      .catch(err => { console.error(err.message); process.exitCode = 1; });
    """
    subprocess.run(["node", "-e", js], input=json.dumps([quote, info, order, cap]),
                   cwd=ROOT, check=True, text=True, timeout=60)


def exercise(destination):
    require(not destination.exists(), "Choose a new file for this exercise.")
    net = Horizon()
    require(net.get("/")["network_passphrase"] == NETWORK, "Testnet required.")
    original, buyer = Keypair.random(), Keypair.random()
    source = net.fund(original.public_key)
    b = _builder(original.public_key, source["sequence"], int(time.time()) + 300)
    b.append_create_account_op(buyer.public_key, "1.15")
    opening = send_setup(net, b, original)
    print("Created buyer before opening FirstSpend", opening["hash"], flush=True)
    data = {"network": "stellar:testnet", "type": "internal SDK exercise",
            "opening": opening["hash"], "payments": []}
    svc = Service(db_path=":memory:")
    merchant = secrets.token_hex(32)

    def session(amount):
        order = svc.dispatch("issue", dict(merchant=merchant, amount=amount))
        handle = dict(id=order["id"], key=secrets.token_hex(32))
        info = svc.dispatch("start", dict(handle, existing=True, publicKey=buyer.raw_public_key().hex(),
                                          total="1.04", external=True, funded=False))
        print("Wallet", info["availableXlm"], "available XLM, existing line", info["hasLine"], flush=True)
        return order, handle

    def store():
        destination.write_text(json.dumps(data, indent=2)+"\n", encoding="utf-8", newline="\n")

    for amount, cap in (("0.96", "0.08"), ("1.04", None)):
        order, handle = session(amount)
        sender = create_payout(buyer.public_key, order["issuer"], "1.04", return_after=240)
        print("External recovery-enabled payout", sender["hash"], flush=True)
        info = svc.dispatch("attach", dict(handle, claim=sender["claim"]))
        quote = svc.dispatch("prepare", dict(handle, cap=cap))
        browser_check(quote, info, order, cap)
        signature = buyer.sign(bytes.fromhex(quote["hash"])).hex()
        print("Signing", amount, "invoice on Testnet", quote["hash"], flush=True)
        receipt = svc.dispatch("submit", dict(handle, hash=quote["hash"], signature=signature))
        checked = svc.dispatch("verify", dict(id=order["id"], hash=quote["hash"]))
        require(receipt == checked and checked["success"], "Merchant verification failed.")
        require(quote["expires"] < sender["reclaimAt"], "Invalid recovery deadline.")
        print("Settled", receipt["ledger"], receipt["cost"], "converted", receipt["buyerTokens"],
              "remaining", flush=True)
        data["payments"].append(dict(order=order, source=sender, info=info,
                                     prepared=quote, cap=cap, receipt=receipt))
        store()

    order, handle = session("1.04")
    def preview(sender):
        info = svc.dispatch("attach", dict(handle, claim=sender["claim"]))
        draft = svc.dispatch("prepare", dict(handle, cap=None))
        browser_check(draft, info, order, None)
        require(draft["expires"] < sender["reclaimAt"], "Recovery cutoff not enforced.")
        data["unsignedUntil"] = draft["expires"]
        print("Unsigned quote stops before sender recovery", draft["expires"], flush=True)
    returned = create_payout(buyer.public_key, order["issuer"], "1.04", return_after=60,
                             reclaim=True, on_created=preview)
    require(returned.get("recovery") == "reclaimed", "Sender could not recover the claim.")
    try:
        svc.dispatch("prepare", dict(handle, cap=None))
    except ValueError as error:
        require("no longer available" in str(error), str(error))
        print("Checkout refused recovered claim", returned["reclaimHash"], flush=True)
    else:
        raise ValueError("A recovered payout still had a quote.")
    after = svc.dispatch("order", dict(id=order["id"]))
    require(after["status"] == "open" and not after["attempts"], "Unexpected merchant attempt.")
    data.update(recovery=returned, localUnpaid=after)
    store()
    print("Saved public transaction evidence. No extension or outside testers participated.")


def verify_terms(payment):
    """Check the displayed details against the same terms used for ledger inspection."""
    info, order, quote, receipt = (payment[k] for k in ("info", "order", "prepared", "receipt"))
    tx = TransactionEnvelope.from_xdr(quote["xdr"], NETWORK)
    require(quote["operations"] == [type(op).__name__ for op in tx.transaction.operations],
            "Displayed operation list differs from the transaction.")
    expected = dict(orderId=order["id"], invoice=order["amount"], cap=payment["cap"],
                    xlm=f"{target(info, order):.7f}", quotedCost=quote["cost"],
                    **{key: info[key] for key in ("buyer", "claim", "total", "funded")})
    require(quote["xlm"] == expected["xlm"] and
            all(receipt[k] == v for k, v in expected.items()), "Receipt terms differ.")


def verify(data):
    from claim_evidence import verify_source
    net = Horizon()
    require(data["network"] == "stellar:testnet" and len(data["payments"]) == 2, "Wrong exercise.")
    row = net.lookup(data["opening"])
    tx = TransactionEnvelope.from_xdr(row["envelope_xdr"], NETWORK)
    first, second = data["payments"]
    buyer = first["info"]["buyer"]
    op, = tx.transaction.operations
    require(row["successful"] and tx.hash_hex() == data["opening"] and
            op.destination == buyer and Decimal(op.starting_balance) == Decimal("1.15"),
            "Unexpected initial Testnet account.")
    for payment in data["payments"]:
        verify_terms(payment)
        source, info, order, quote = (payment[k] for k in ("source", "info", "order", "prepared"))
        # An external claim comes from its sender. info.origin is checkout setup.
        verify_source(net, source)
        require(info["buyer"] == buyer and info["existing"] and info["external"] and
                all(info[k] == source[k] for k in ("issuer", "buyer", "total", "claim",
                                                   "reclaimer", "reclaimAt")) and
                quote["expires"] < source["reclaimAt"], "Payout mismatch.")
        result = inspect_payment(order, info, quote, payment["cap"], net=net)
        require(result["success"] and all(payment["receipt"][k] == v for k, v in result.items())
                and int(row["ledger"]) < result["ledger"], "Settlement differs from the receipt.")
        print("Verified", result["hash"], "ledger", result["ledger"], "paid", result["shopTokens"])
    require(first["info"]["sponsor"] == second["info"]["sponsor"] and
            not first["info"]["hasLine"] and second["info"]["hasLine"] and
            first["receipt"]["ledger"] < second["receipt"]["ledger"] and
            first["info"]["claim"] != second["info"]["claim"], "Wrong account sequence.")
    verify_source(net, data["recovery"])
    require(data["recovery"]["buyer"] == buyer and data["recovery"]["reclaimHash"] and
            data["recovery"]["issuer"] == first["info"]["issuer"] == second["info"]["issuer"] and
            data["recovery"]["total"] == data["localUnpaid"]["amount"] and
            data["localUnpaid"]["status"] == "open" and not data["localUnpaid"]["attempts"] and
            data["unsignedUntil"] < data["recovery"]["reclaimAt"], "Unexpected recovery.")
    print("Verified account creation, both payouts, payments and sender recovery.")
    print("Quote refusal and the unsubmitted invoice are local observations.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--run", type=Path, help="Create an internal Testnet exercise at a new path.")
    mode.add_argument("--check", type=Path, default=ARCHIVE, help="Read-only evidence check.")
    args = parser.parse_args()
    if args.run:
        exercise(args.run)
    else:
        verify(json.loads(args.check.read_text(encoding="utf8")))
