"""Create an independent DEMO claim for a disposable FirstSpend Testnet buyer.

Example: python external_payout.py --buyer G... --issuer G... --amount 1.04
Add --return-after 86400 for a sender recovery window. To exercise actual
recovery, use --return-after 45 --reclaim and keep this process running.

This standalone payer never contacts the application server, reads its session
or accesses the shop's keys. It uses Friendbot and the public Testnet order book.
"""

import argparse
from datetime import datetime
import json
import time

import requests
from stellar_sdk import Account, Asset, Claimant, ClaimPredicate, Keypair, TransactionBuilder

from engine import BASE_FEE, MAX_AGE, NETWORK, XLM, Horizon, Pending, amount, creation_id


def _submit(net, builder, payer):
    tx = builder.build()
    tx.sign(payer)
    try:
        net.post(tx)
        row = net.lookup(tx.hash_hex())
    except (Pending, requests.RequestException) as error:
        raise ValueError("Unknown result. Check this Testnet hash before trying again: " + tx.hash_hex()) from error
    if row["successful"] is not True or row["hash"] != tx.hash_hex():
        raise ValueError("Stellar declined the Testnet transaction " + tx.hash_hex())
    return row


def _recover(net, payer, receipt):
    """Wait for ledger eligibility, then claim with the in-memory sender key."""
    cutoff = receipt["reclaimAt"]
    time.sleep(max(0, cutoff - time.time()))
    for _ in range(12):
        ledger = net.get("/ledgers", order="desc", limit=1)["_embedded"]["records"][0]
        closed = int(datetime.fromisoformat(ledger["closed_at"]).timestamp())
        if closed >= cutoff:
            break
        time.sleep(2)
    else:
        raise ValueError("The latest Testnet ledger has not reached the recovery time.")
    if net.get("/claimable_balances/" + receipt["claim"], optional=True) is None:
        return {"recovery": "payout-unavailable"}
    account = net.get("/accounts/" + payer.public_key)
    builder = TransactionBuilder(Account(payer.public_key, int(account["sequence"])), NETWORK, BASE_FEE)
    builder.add_time_bounds(cutoff, closed + MAX_AGE)
    builder.append_claim_claimable_balance_op(receipt["claim"])
    row = _submit(net, builder, payer)
    return {"recovery": "reclaimed", "reclaimHash": row["hash"], "reclaimLedger": row["ledger"]}


def create_payout(buyer, issuer, total, net=None, *, return_after=None, reclaim=False, on_created=None):
    """Create the payout and optionally exercise sender recovery in this process."""
    if return_after is not None and (type(return_after) is not int or not 1 <= return_after <= 31536000):
        raise ValueError("Use a positive recovery delay of at most one year, in seconds.")
    if reclaim and return_after is None:
        raise ValueError("--reclaim requires --return-after SECONDS.")
    for value in (buyer, issuer):
        Keypair.from_public_key(value)
    if buyer == issuer:
        raise ValueError("Use distinct Testnet accounts.")
    limit = amount(total) * 6  # Controlled Testnet ask. Never send more than 6 XLM per DEMO.
    asset = Asset("DEMO", issuer)
    net = net or Horizon()
    if net.get("/")["network_passphrase"] != NETWORK:
        raise ValueError("Expected Stellar Testnet.")
    for address in (buyer, issuer):
        if not net.get("/accounts/" + address, optional=True):
            raise ValueError("Create the external payout wallet before running this command.")
    payer = Keypair.random()
    account = net.fund(payer.public_key)
    b = TransactionBuilder(Account(payer.public_key, int(account["sequence"])), NETWORK, BASE_FEE)
    now = int(time.time())
    claimants = [Claimant(buyer)]
    terms = {}
    expires = now + MAX_AGE
    if return_after is not None:
        cutoff = now + return_after
        after = ClaimPredicate.predicate_not(ClaimPredicate.predicate_before_absolute_time(cutoff))
        claimants.append(Claimant(payer.public_key, after))
        terms = dict(reclaimAt=cutoff, reclaimer=payer.public_key)
        expires = min(expires, cutoff - 1)
    b.add_time_bounds(0, expires)
    b.append_change_trust_op(asset)
    b.append_path_payment_strict_receive_op(payer.public_key, XLM, str(limit), asset, total, [])
    b.append_create_claimable_balance_op(asset, total, claimants)
    row = _submit(net, b, payer)
    receipt = dict(network="stellar:testnet", buyer=buyer, issuer=issuer, payer=payer.public_key,
                   total=total, claim=creation_id(row), hash=row["hash"], **terms)
    if on_created:
        on_created(dict(receipt))
    if reclaim:
        receipt.update(_recover(net, payer, receipt))
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--buyer", required=True)
    parser.add_argument("--issuer", required=True)
    parser.add_argument("--amount", required=True, help="DEMO amount with exactly two places, e.g. 1.04")
    parser.add_argument("--return-after", type=int, metavar="SECONDS",
                        help="Let the sender recover an unused payout after this delay from creation setup.")
    parser.add_argument("--reclaim", action="store_true",
                        help="Keep the sender in memory and recover the unused payout when eligible.")
    args = parser.parse_args()
    try:
        receipt = create_payout(args.buyer, args.issuer, args.amount, return_after=args.return_after,
                                reclaim=args.reclaim, on_created=_print_receipt if args.reclaim else None)
        _print_receipt(receipt)
    except (ValueError, requests.RequestException) as error:
        parser.exit(1, f"{error}\n")


def _print_receipt(receipt):
    print(json.dumps(receipt, indent=2), flush=True)


if __name__ == "__main__":
    main()
