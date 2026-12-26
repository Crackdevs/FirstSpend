"""Read-only Testnet checks for external_payout.py creation and recovery receipts."""

from datetime import datetime
from decimal import Decimal
import re

from stellar_sdk import Asset, Claimant, ClaimPredicate, TransactionEnvelope
from stellar_sdk.operation import ClaimClaimableBalance, CreateClaimableBalance

from engine import NETWORK, amount, creation_id


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _read(net, txid, payer):
    _require(isinstance(txid, str) and re.fullmatch("[0-9a-f]{64}", txid), "Invalid transaction hash.")
    row = net.lookup(txid)
    envelope = TransactionEnvelope.from_xdr(row["envelope_xdr"], NETWORK)
    tx = envelope.transaction
    _require(row["successful"] is True and row["hash"] == txid == envelope.hash_hex()
             and tx.source.account_id == payer and tx.operations,
             "Expected a successful Stellar Testnet transaction from the payout sender.")
    op = tx.operations[-1]
    _require((op.source or tx.source).account_id == payer, "Unexpected operation source.")
    return row, tx, op


def _closed_at(row):
    closed = datetime.fromisoformat(row["created_at"])
    _require(closed.tzinfo is not None, "Missing timezone on the ledger close time.")
    return closed.timestamp()


def verify_source(net, source):
    """Check the sender's exact creation and optional recovery on Stellar Testnet."""
    try:
        payer, buyer, issuer = source["payer"], source["buyer"], source["issuer"]
        _require(source["network"] == "stellar:testnet" and len({payer, buyer, issuer}) == 3,
                 "Expected three distinct Testnet accounts.")
        row, _, op = _read(net, source["hash"], payer)
        expected = [Claimant(buyer)]
        if "reclaimAt" in source or "reclaimer" in source:
            cutoff = source["reclaimAt"]
            _require(source["reclaimer"] == payer and type(cutoff) is int and _closed_at(row) < cutoff,
                     "Expected a future recovery time for the payout sender.")
            pred = ClaimPredicate.predicate_not(ClaimPredicate.predicate_before_absolute_time(cutoff))
            expected.append(Claimant(payer, pred))
        _require(isinstance(op, CreateClaimableBalance) and op.asset == Asset("DEMO", issuer)
                 and Decimal(op.amount) == amount(source["total"]) and op.claimants == expected
                 and creation_id(row) == source["claim"],
                 "The claim, asset, amount, buyer or recovery terms do not match the payout.")
        if "reclaimHash" in source:
            _require(len(expected) == 2 and source.get("recovery", "reclaimed") == "reclaimed",
                     "Recovery requires a returnable payout.")
            row, tx, op = _read(net, source["reclaimHash"], payer)
            _require(len(tx.operations) == 1 and isinstance(op, ClaimClaimableBalance)
                     and op.balance_id == source["claim"] and _closed_at(row) >= source["reclaimAt"]
                     and ("reclaimLedger" not in source or source["reclaimLedger"] == row["ledger"]),
                     "The recovery does not match the claim, sender, ledger or release time.")
        else:
            _require("reclaimLedger" not in source and "recovery" not in source,
                     "Cannot verify a sender recovery without its transaction hash.")
        return True
    except (KeyError, IndexError, AttributeError, TypeError, ArithmeticError) as exc:
        raise ValueError("Incomplete or malformed payout evidence.") from exc
