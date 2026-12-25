"""Read-only FirstSpend proof checks. No signing, faucet, or transaction submissions.

python evidence.py --capture [--small-origin TESTNET_PAYMENT_SOURCE_HASH]
python evidence.py
"""
from __future__ import annotations

import argparse
from contextlib import closing
from decimal import Decimal
import json
from pathlib import Path
import re
import sqlite3
import time

import requests
from stellar_sdk import Asset, Claimant, TransactionEnvelope
from stellar_sdk.operation import CreateClaimableBalance

import engine
from orders import DEFAULT_DB

ARCHIVE = Path(__file__).resolve().parent / "docs" / "proof-v2.json"
NOTE = ("The untouched invoice was open in the local journal at capture time. "
        "Only submitted transactions and payout creation are checked on Stellar Testnet.")
# Never serialize a database row, the session fingerprint, the merchant credential,
# or a whole context. Only public attributes needed for independent checks leave SQLite.
TERMS = ("id", "amount", "shop", "issuer", "created", "expires")
INFO = ("network", "issuer", "shop", "buyer", "sponsor", "claim", "total",
        "funded", "external", "origin")
PREPARED = ("hash", "xdr", "expires")
RECEIPT = ("hash", "ledger", "success", "claimAvailable", "buyerTokens", "buyerXlm",
           "shopTokens", "sponsoring", "fee", "code", "cost")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def only(row, keys):
    return {key: row[key] for key in keys}


def digest(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value)


def _case(db, order):
    attempts = []
    for item in db.execute("""
        SELECT hash, state, context, receipt FROM attempts WHERE invoice=? ORDER BY rowid
    """, (order["id"],)):
        require(item["state"] != "pending", "Wait for the original transaction to settle.")
        context = json.loads(item["context"])
        receipt = json.loads(item["receipt"])
        require(item["hash"] == receipt["hash"] and receipt["orderId"] == order["id"]
                and (item["state"] == "paid") == receipt["success"], "Inconsistent order history.")
        attempts.append(dict(info=only(context["info"], INFO),
                             prepared=only(context["prepared"], PREPARED),
                             cap=context["cap"], receipt=only(receipt, RECEIPT)))
    return {"order": only(order, TERMS), "attempts": attempts}


def _paid(db, price):
    return db.execute("""
        SELECT i.id, i.amount, i.shop, i.issuer, i.created, i.expires
        FROM invoices i JOIN attempts a ON i.id=a.invoice
        WHERE i.amount=? AND a.state='paid' ORDER BY a.rowid DESC
    """, (price,))


def capture(path=DEFAULT_DB, small_origin=None):
    """Take one consistent, read-only snapshot. No network access is required."""
    with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only = ON")
        db.execute("BEGIN")
        now = int(time.time())
        for row in _paid(db, "35.00"):
            paid = _case(db, row)
            attempts = paid["attempts"]
            if ([a["cap"] for a in attempts] != ["0.10", "0.15"]
                    or attempts[0]["receipt"]["code"] != "op_over_source_max"
                    or attempts[0]["info"] != attempts[1]["info"]):
                continue
            untouched = db.execute("""
                SELECT i.id, i.amount, i.shop, i.issuer, i.created, i.expires
                FROM invoices i WHERE i.amount='35.00' AND i.shop=? AND i.issuer=?
                AND i.expires>? AND NOT EXISTS (SELECT 1 FROM attempts a WHERE a.invoice=i.id)
                ORDER BY i.rowid DESC LIMIT 1
            """, (row["shop"], row["issuer"], now)).fetchone()
            if untouched:
                break
        else:
            raise ValueError("Need a 35.00 price rejection and retry, plus another open 35.00 invoice.")
        data = dict(version=2, network="stellar:testnet", capturedAt=now, note=NOTE,
                    paid=paid, untouched=_case(db, untouched))
        for row in _paid(db, "0.80"):
            if any(row[k] != paid["order"][k] for k in ("issuer", "shop")):
                continue
            small = _case(db, row)
            if small["attempts"][-1]["info"]["total"] == "1.04":
                data["small"] = small
                break
        if small_origin:
            require(digest(small_origin) and "small" in data
                    and data["small"]["attempts"][-1]["info"]["external"],
                    "Supply a 64-character transaction hash for a completed external small payout.")
            data["small"]["claimOrigin"] = small_origin
    validate(data)
    return data


def _check_attempt(order, attempt):
    info, prepared, cap, result = (attempt[k] for k in ("info", "prepared", "cap", "receipt"))
    require(digest(info["origin"]) and digest(prepared["hash"]) and prepared["hash"] == result["hash"]
            and type(info["external"]) is bool, "Invalid public identifiers.")
    tx = TransactionEnvelope.from_xdr(prepared["xdr"], engine.NETWORK)
    expected = engine._payment(order, info, cap, tx.transaction.sequence - 1, prepared["expires"])
    require(expected.to_xdr() == prepared["xdr"] and expected.hash_hex() == prepared["hash"],
            "Draft must be the unsigned envelope matching this exact invoice.")
    require(type(result["ledger"]) is int and result["ledger"] > 0 and type(result["success"]) is bool
            and type(result["claimAvailable"]) is bool and result["sponsoring"] == 0
            and type(result["sponsoring"]) is int and re.fullmatch(r"[0-9]{1,12}", result["fee"])
            and result["code"] in ("tx_success", "op_over_source_max", "op_no_trust",
                                   "op_too_few_offers", "tx_failed"), "Invalid receipt fields.")
    for name in ("buyerTokens", "buyerXlm", "shopTokens", "cost"):
        require(re.fullmatch(r"[0-9]{1,2}\.[0-9]{7}", result[name]), "Unexpected receipt amount.")
    require(Decimal(result["shopTokens"]) == (Decimal(order["amount"]) if result["success"] else 0),
            "Receipt credit does not match order.")


def validate(data):
    """Validate public structure, unsigned envelopes and the relationships between invoices."""
    require(data["version"] == 2 and data["network"] == "stellar:testnet", "Wrong archive or network.")
    now = data["capturedAt"]
    paid, other = data["paid"], data["untouched"]
    require(paid["order"]["amount"] == other["order"]["amount"] == "35.00"
            and not other["attempts"] and other["order"]["expires"] > now,
            "Expected a second untouched invoice open at capture time.")
    attempts = paid["attempts"]
    require([a["cap"] for a in attempts] == ["0.10", "0.15"]
            and attempts[0]["info"] == attempts[1]["info"], "The retry must use the original payout.")
    failed, settled = (attempt["receipt"] for attempt in attempts)
    require(not failed["success"] and failed["claimAvailable"] and failed["code"] == "op_over_source_max"
            and settled["success"] and not settled["claimAvailable"]
            and failed["ledger"] < settled["ledger"], "Expected a price rejection then a later payment.")
    if "small" in data:
        small = data["small"]
        final = small["attempts"][-1]
        require(small["order"]["amount"] == "0.80" and final["info"]["total"] == "1.04"
                and final["receipt"]["success"] and final["info"]["claim"] != attempts[0]["info"]["claim"],
                "Expected a separate paid 0.80 order from a 1.04 payout.")
        if "claimOrigin" in small:
            require(digest(small["claimOrigin"]) and final["info"]["external"], "Invalid external payout hash.")

    ids = set()
    for key in ("paid", "untouched", "small"):
        if key not in data:
            continue
        case = data[key]
        order = case["order"]
        engine.order_digest(order)
        require(order["id"] not in ids and type(order["created"]) is int
                and 0 < order["created"] <= now and order["expires"] == order["created"] + 3600
                and all(order[k] == paid["order"][k] for k in ("shop", "issuer")),
                "Invoices must have distinct IDs and the same merchant and issuer.")
        ids.add(order["id"])
        for attempt in case["attempts"]:
            _check_attempt(order, attempt)


def _check_creation(row, info, txid):
    """The claim amount is in the creation transaction, outside the spending envelope."""
    tx = TransactionEnvelope.from_xdr(row["envelope_xdr"], engine.NETWORK)
    op = tx.transaction.operations[-1]
    require(row["successful"] is True and row["hash"] == tx.hash_hex() == txid
            and isinstance(op, CreateClaimableBalance)
            and op.asset == Asset("DEMO", info["issuer"]) and Decimal(op.amount) == Decimal(info["total"])
            and op.claimants == [Claimant(info["buyer"])]
            and engine.creation_id(row) == info["claim"], "Payout creation does not match the archived claim.")


def verify(data, net=None):
    validate(data)
    net = net or engine.Horizon()
    lines = []
    checked = set()
    for key in ("paid", "small"):
        if key not in data:
            continue
        case = data[key]
        order = case["order"]
        for attempt in case["attempts"]:
            info, prepared = attempt["info"], attempt["prepared"]
            if info["claim"] not in checked:
                source = case.get("claimOrigin") if info["external"] else info["origin"]
                if source:
                    _check_creation(net.lookup(source), info, source)
                    lines.append(f"Claim {info['claim'][-12:]} created for {info['total']} DEMO.")
                else:
                    lines.append("External payout origin unavailable. Payout size is local evidence only.")
                checked.add(info["claim"])
            live = engine.inspect_payment(order, info, prepared, attempt["cap"], net=net)
            require(live == attempt["receipt"], "Saved receipt differs from the Testnet transaction.")
            state = "paid" if live["success"] else "rolled back"
            lines.append(f"Ledger {live['ledger']}  {state}  {order['amount']} DEMO invoice "
                         f"{order['id'][:8]}  {live['hash']}")
    lines.append("Verified one claim and invoice across the price rejection and successful retry.")
    lines.append(f"Second invoice {data['untouched']['order']['id'][:8]} was open at capture. " + NOTE)
    return lines


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", action="store_true", help="Export a public snapshot from the local journal.")
    parser.add_argument("--small-origin", help="Creation transaction hash printed by external_payout.py.")
    args = parser.parse_args()
    if args.small_origin and not args.capture:
        parser.error("Use --small-origin together with --capture.")
    try:
        if args.capture:
            proof = capture(small_origin=args.small_origin)
            ARCHIVE.write_text(json.dumps(proof, indent=2, allow_nan=False) + "\n", encoding="utf8")
            print(f"Saved {ARCHIVE.name}. Run python evidence.py to verify against Stellar Testnet.")
        else:
            for line in verify(json.loads(ARCHIVE.read_text(encoding="utf8"))):
                print(line)
    except engine.Pending:
        parser.exit(1, "Transaction unavailable or mismatched. Testnet history can expire.\n")
    except (OSError, sqlite3.Error, ValueError, KeyError, TypeError, IndexError, AttributeError,
            ArithmeticError, requests.RequestException) as exc:
        parser.exit(1, f"Evidence check failed. {exc}\n")


if __name__ == "__main__":
    main()
